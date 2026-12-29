import csv
import io
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload
from app.models import Customer, Invoice, Order, OrderItem, Product, ShopSettings


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_shop_settings(db: Session) -> ShopSettings:
    s = db.query(ShopSettings).first()
    if not s:
        s = ShopSettings()
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def serialize_product(p: Product) -> Dict[str, Any]:
    return {
        "id": p.id,
        "sku": p.sku,
        "name_en": p.name_en,
        "name_te": p.name_te,
        "name_hi": p.name_hi,
        "aliases": p.aliases or "",
        "category": p.category,
        "unit": p.unit,
        "price": round(float(p.price), 2),
        "cost_price": round(float(p.cost_price), 2),
        "stock_qty": round(float(p.stock_qty), 2),
        "low_stock_threshold": round(float(p.low_stock_threshold), 2),
        "gst_rate": round(float(p.gst_rate), 2),
        "is_low_stock": float(p.stock_qty) <= float(p.low_stock_threshold),
        "is_active": bool(p.is_active),
    }


def serialize_order(o: Order) -> Dict[str, Any]:
    return {
        "id": o.id,
        "order_number": o.order_number,
        "customer_name": o.customer_name,
        "customer_phone": o.customer_phone,
        "status": o.status,
        "payment_status": o.payment_status,
        "subtotal": round(float(o.subtotal), 2),
        "tax_amount": round(float(o.tax_amount), 2),
        "discount": round(float(o.discount), 2),
        "total_amount": round(float(o.total_amount), 2),
        "source": o.source,
        "notes": o.notes or "",
        "created_at": o.created_at.isoformat(),
        "invoice_id": o.invoice.id if o.invoice else None,
        "invoice_number": o.invoice.invoice_number if o.invoice else None,
        "items": [
            {
                "id": it.id,
                "product_id": it.product_id,
                "product_name": it.product_name,
                "quantity": round(float(it.quantity), 2),
                "unit": it.unit,
                "unit_price": round(float(it.unit_price), 2),
                "gst_rate": round(float(it.gst_rate), 2),
                "line_total": round(float(it.line_total), 2),
            }
            for it in o.items
        ],
    }


def serialize_invoice(inv: Invoice) -> Dict[str, Any]:
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "order_id": inv.order_id,
        "order_number": inv.order.order_number if inv.order else None,
        "customer_name": inv.customer_name,
        "customer_phone": inv.customer_phone,
        "subtotal": round(float(inv.subtotal), 2),
        "tax_amount": round(float(inv.tax_amount), 2),
        "discount": round(float(inv.discount), 2),
        "total_amount": round(float(inv.total_amount), 2),
        "issued_at": inv.issued_at.isoformat(),
        "items": [
            {
                "product_name": it.product_name,
                "quantity": round(float(it.quantity), 2),
                "unit": it.unit,
                "unit_price": round(float(it.unit_price), 2),
                "gst_rate": round(float(it.gst_rate), 2),
                "line_total": round(float(it.line_total), 2),
            }
            for it in (inv.order.items if inv.order else [])
        ],
    }


def _next_number(db: Session, model, col_name: str, prefix: str, start: int = 1001) -> str:
    rows = db.query(getattr(model, col_name)).all()
    max_num = start - 1
    for (val,) in rows:
        if val and val.startswith(prefix):
            m = re.search(r"(\d+)$", val)
            if m:
                max_num = max(max_num, int(m.group(1)))
    return f"{prefix}{max_num + 1}"


def generate_sku(db: Session, category: str) -> str:
    prefix = re.sub(r"[^A-Za-z]", "", category)[:3].upper() or "PRD"
    rows = db.query(Product.sku).all()
    existing = {r[0] for r in rows}
    idx = len(existing) + 101
    while f"{prefix}-{idx}" in existing:
        idx += 1
    return f"{prefix}-{idx}"


def product_search_terms(p: Product) -> List[str]:
    terms = [p.name_en, p.name_te, p.name_hi]
    if p.aliases:
        terms.extend([a.strip() for a in p.aliases.split(",") if a.strip()])
    return [t.lower() for t in terms if t and t.strip()]


def find_best_product_matches(db: Session, query: str, limit: int = 5) -> List[Product]:
    q = query.strip().lower()
    if not q:
        return []
    products = db.query(Product).filter(Product.is_active == True).all()
    scored: List[Tuple[int, Product]] = []
    for p in products:
        score = 0
        terms = product_search_terms(p)
        for t in terms:
            if q == t:
                score = max(score, 100)
            elif t in q and len(t) >= 2:
                score = max(score, 70 + min(len(t), 20))
            elif q in t and len(q) >= 2:
                score = max(score, 60 + min(len(q), 20))
        if score == 0:
            q_tokens = [tok for tok in re.split(r"\W+", q) if len(tok) >= 2]
            for tok in q_tokens:
                for t in terms:
                    if tok == t:
                        score = max(score, 50)
                    elif tok in t:
                        score = max(score, 30)
        if score > 0:
            scored.append((score, p))
    scored.sort(key=lambda x: (-x[0], x[1].name_en))
    return [p for _, p in scored[:limit]]


def get_low_stock_products(db: Session) -> List[Product]:
    products = db.query(Product).filter(Product.is_active == True).all()
    low = [p for p in products if float(p.stock_qty) <= float(p.low_stock_threshold)]
    low.sort(key=lambda p: (float(p.stock_qty) - float(p.low_stock_threshold)))
    return low


def create_order(
    db: Session,
    customer_name: str,
    items_input: List[Dict[str, Any]],
    customer_phone: Optional[str] = None,
    discount: float = 0.0,
    status: str = "completed",
    payment_status: str = "paid",
    source: str = "dashboard",
    auto_invoice: bool = True,
    notes: str = "",
) -> Order:
    if not items_input:
        raise ValueError("Order must contain at least one item.")

    clean_customer = (customer_name or "").strip() or "Walk-in Customer"
    customer = (
        db.query(Customer).filter(Customer.name.ilike(clean_customer)).first()
    )
    if not customer and clean_customer.lower() != "walk-in customer":
        customer = Customer(name=clean_customer, phone=customer_phone)
        db.add(customer)
        db.flush()

    subtotal = 0.0
    tax_amount = 0.0
    order_items: List[OrderItem] = []

    for entry in items_input:
        product = db.query(Product).filter(Product.id == int(entry["product_id"])).first()
        if not product:
            raise ValueError(f"Product ID {entry['product_id']} not found.")
        qty = float(entry["quantity"])
        if qty <= 0:
            raise ValueError(f"Quantity for {product.name_en} must be greater than zero.")
        if float(product.stock_qty) < qty:
            raise ValueError(
                f"Insufficient stock for {product.name_en}: available {product.stock_qty} {product.unit}, requested {qty} {product.unit}."
            )

        product.stock_qty = round(float(product.stock_qty) - qty, 2)
        base_line = round(float(product.price) * qty, 2)
        line_tax = round(base_line * (float(product.gst_rate) / 100.0), 2)
        subtotal += base_line
        tax_amount += line_tax

        order_items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name_en,
                quantity=qty,
                unit=product.unit,
                unit_price=float(product.price),
                gst_rate=float(product.gst_rate),
                line_total=round(base_line + line_tax, 2),
            )
        )

    subtotal = round(subtotal, 2)
    tax_amount = round(tax_amount, 2)
    discount = round(min(float(discount or 0.0), subtotal + tax_amount), 2)
    total = round(max(0.0, subtotal + tax_amount - discount), 2)

    order_number = _next_number(db, Order, "order_number", "ORD-")
    order = Order(
        order_number=order_number,
        customer_id=customer.id if customer else None,
        customer_name=clean_customer,
        customer_phone=customer_phone or (customer.phone if customer else None),
        status=status if status in ("pending", "confirmed", "completed", "cancelled") else "completed",
        payment_status=payment_status if payment_status in ("paid", "unpaid") else "paid",
        subtotal=subtotal,
        tax_amount=tax_amount,
        discount=discount,
        total_amount=total,
        source=source,
        notes=notes,
        items=order_items,
    )
    db.add(order)
    db.flush()

    if auto_invoice:
        inv_number = _next_number(db, Invoice, "invoice_number", "INV-")
        inv = Invoice(
            invoice_number=inv_number,
            order_id=order.id,
            customer_name=order.customer_name,
            customer_phone=order.customer_phone,
            subtotal=order.subtotal,
            tax_amount=order.tax_amount,
            discount=order.discount,
            total_amount=order.total_amount,
        )
        db.add(inv)

    db.commit()
    db.refresh(order)
    return (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.id == order.id)
        .first()
    )


def get_order_by_ref(db: Session, ref: str) -> Optional[Order]:
    r = ref.strip().upper()
    q = db.query(Order).options(joinedload(Order.items), joinedload(Order.invoice))
    order = q.filter(Order.order_number == r).first()
    if order:
        return order
    m = re.search(r"(\d+)", r)
    if m:
        num = m.group(1)
        order = q.filter(Order.order_number == f"ORD-{num}").first()
        if order:
            return order
        if num.isdigit():
            order = q.filter(Order.id == int(num)).first()
            if order:
                return order
    return None


def generate_invoice_for_order(db: Session, order: Order) -> Invoice:
    if order.invoice:
        return order.invoice
    inv_number = _next_number(db, Invoice, "invoice_number", "INV-")
    inv = Invoice(
        invoice_number=inv_number,
        order_id=order.id,
        customer_name=order.customer_name,
        customer_phone=order.customer_phone,
        subtotal=order.subtotal,
        tax_amount=order.tax_amount,
        discount=order.discount,
        total_amount=order.total_amount,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return (
        db.query(Invoice)
        .options(joinedload(Invoice.order).joinedload(Order.items))
        .filter(Invoice.id == inv.id)
        .first()
    )


def update_order(
    db: Session,
    order: Order,
    status: Optional[str] = None,
    payment_status: Optional[str] = None,
) -> Order:
    if status and status in ("pending", "confirmed", "completed", "cancelled"):
        old_status = order.status
        order.status = status
        # Restore stock when cancelling an active order
        if status == "cancelled" and old_status != "cancelled":
            for it in order.items:
                if it.product_id:
                    p = db.query(Product).filter(Product.id == it.product_id).first()
                    if p:
                        p.stock_qty = round(float(p.stock_qty) + float(it.quantity), 2)
    if payment_status and payment_status in ("paid", "unpaid"):
        order.payment_status = payment_status
    db.commit()
    db.refresh(order)
    return (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.id == order.id)
        .first()
    )


def get_sales_summary(db: Session, period: str = "today") -> Dict[str, Any]:
    now = utcnow_naive()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "yesterday":
        start = today_start - timedelta(days=1)
        end = today_start
    elif period == "week":
        start = today_start - timedelta(days=6)
        end = now + timedelta(seconds=1)
    elif period == "month":
        start = today_start - timedelta(days=29)
        end = now + timedelta(seconds=1)
    elif period == "all":
        start = datetime(2000, 1, 1)
        end = now + timedelta(seconds=1)
    else:
        period = "today"
        start = today_start
        end = now + timedelta(seconds=1)

    orders = (
        db.query(Order)
        .filter(
            Order.created_at >= start,
            Order.created_at < end,
            Order.status != "cancelled",
        )
        .all()
    )
    revenue = round(sum(float(o.total_amount) for o in orders), 2)
    tax = round(sum(float(o.tax_amount) for o in orders), 2)
    order_count = len(orders)
    paid_count = sum(1 for o in orders if o.payment_status == "paid")
    unpaid_amount = round(
        sum(float(o.total_amount) for o in orders if o.payment_status == "unpaid"), 2
    )
    avg_order = round(revenue / order_count, 2) if order_count > 0 else 0.0

    return {
        "period": period,
        "revenue": revenue,
        "tax_collected": tax,
        "order_count": order_count,
        "paid_orders": paid_count,
        "unpaid_amount": unpaid_amount,
        "avg_order_value": avg_order,
    }


def get_unpaid_report(db: Session, target_date: Optional[str] = None) -> Dict[str, Any]:
    """Return all unpaid orders, total due, today's due, and day-wise unpaid breakdown."""
    now = utcnow_naive()
    today_date = now.date().isoformat()

    unpaid_orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.status != "cancelled", Order.payment_status == "unpaid")
        .order_by(Order.created_at.desc())
        .all()
    )

    by_date_map: Dict[str, Dict[str, Any]] = {}
    today_list: List[Dict[str, Any]] = []
    filtered_list: List[Dict[str, Any]] = []
    total_amount = 0.0
    today_amount = 0.0

    clean_date = (target_date or "").strip()
    if clean_date.lower() in ("", "all"):
        selected_date = None
    else:
        selected_date = clean_date

    for o in unpaid_orders:
        od_date = o.created_at.date()
        dkey = od_date.isoformat()
        amt = round(float(o.total_amount), 2)
        total_amount = round(total_amount + amt, 2)
        ser = serialize_order(o)

        if dkey == today_date:
            today_amount = round(today_amount + amt, 2)
            today_list.append(ser)

        if selected_date is None or dkey == selected_date:
            filtered_list.append(ser)

        if dkey not in by_date_map:
            by_date_map[dkey] = {
                "date": dkey,
                "label": od_date.strftime("%d %b %Y"),
                "count": 0,
                "amount": 0.0,
                "customers": [],
            }
        entry = by_date_map[dkey]
        entry["count"] += 1
        entry["amount"] = round(entry["amount"] + amt, 2)
        if o.customer_name not in entry["customers"]:
            entry["customers"].append(o.customer_name)

    by_date = [by_date_map[k] for k in sorted(by_date_map.keys(), reverse=True)]
    filtered_amount = round(sum(float(x["total_amount"]) for x in filtered_list), 2)

    return {
        "today_date": today_date,
        "selected_date": selected_date or "all",
        "today_unpaid_amount": today_amount,
        "today_unpaid_count": len(today_list),
        "total_unpaid_amount": total_amount,
        "total_unpaid_count": len(unpaid_orders),
        "filtered_unpaid_amount": filtered_amount,
        "filtered_unpaid_count": len(filtered_list),
        "by_date": by_date,
        "orders": filtered_list,
    }


def get_daily_income(
    db: Session,
    days: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Return day-wise income breakdown (total, paid, unpaid, tax, unpaid customers)."""
    q = db.query(Order).filter(Order.status != "cancelled")
    now = utcnow_naive()
    if days and days > 0:
        cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
        q = q.filter(Order.created_at >= cutoff)
    orders = q.order_by(Order.created_at.desc()).all()

    day_map: Dict[str, Dict[str, Any]] = {}
    for o in orders:
        od = o.created_at.date()
        dkey = od.isoformat()
        if start_date and dkey < start_date:
            continue
        if end_date and dkey > end_date:
            continue

        if dkey not in day_map:
            day_map[dkey] = {
                "date": dkey,
                "label": od.strftime("%d %b %Y"),
                "weekday": od.strftime("%a"),
                "orders": 0,
                "total_income": 0.0,
                "paid_income": 0.0,
                "unpaid_amount": 0.0,
                "unpaid_count": 0,
                "unpaid_customers": [],
                "tax_collected": 0.0,
            }
        row = day_map[dkey]
        amt = float(o.total_amount)
        row["orders"] += 1
        row["total_income"] = round(row["total_income"] + amt, 2)
        row["tax_collected"] = round(row["tax_collected"] + float(o.tax_amount), 2)
        if o.payment_status == "unpaid":
            row["unpaid_amount"] = round(row["unpaid_amount"] + amt, 2)
            row["unpaid_count"] += 1
            if o.customer_name not in row["unpaid_customers"]:
                row["unpaid_customers"].append(o.customer_name)
        else:
            row["paid_income"] = round(row["paid_income"] + amt, 2)

    rows = [day_map[k] for k in sorted(day_map.keys(), reverse=True)]
    totals = {
        "days_count": len(rows),
        "orders": sum(r["orders"] for r in rows),
        "total_income": round(sum(r["total_income"] for r in rows), 2),
        "paid_income": round(sum(r["paid_income"] for r in rows), 2),
        "unpaid_amount": round(sum(r["unpaid_amount"] for r in rows), 2),
        "unpaid_count": sum(r["unpaid_count"] for r in rows),
        "tax_collected": round(sum(r["tax_collected"] for r in rows), 2),
    }
    return {"rows": rows, "totals": totals}


def get_dashboard_data(db: Session) -> Dict[str, Any]:
    now = utcnow_naive()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    all_orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.status != "cancelled")
        .order_by(Order.created_at.desc())
        .all()
    )
    products = db.query(Product).filter(Product.is_active == True).all()
    product_cat_map = {p.id: p.category for p in products}

    today_summary = get_sales_summary(db, "today")
    week_summary = get_sales_summary(db, "week")
    month_summary = get_sales_summary(db, "month")
    low_stock = get_low_stock_products(db)
    unpaid_report = get_unpaid_report(db, None)
    daily_income = get_daily_income(db)

    # Daily series (last 14 days)
    daily_map: Dict[str, Dict[str, Any]] = {}
    for days_ago in range(13, -1, -1):
        d = (today_start - timedelta(days=days_ago)).date()
        key = d.isoformat()
        daily_map[key] = {
            "label": d.strftime("%d %b"),
            "date": key,
            "revenue": 0.0,
            "orders": 0,
        }

    # Weekly series (last 4 weeks)
    weekly_buckets = []
    for w in range(3, -1, -1):
        w_end = today_start - timedelta(days=w * 7)
        w_start = w_end - timedelta(days=6)
        weekly_buckets.append(
            {
                "label": f"{w_start.strftime('%d %b')}-{w_end.strftime('%d %b')}",
                "start": w_start.date(),
                "end": w_end.date(),
                "revenue": 0.0,
                "orders": 0,
            }
        )

    # Monthly series (last 6 months approximation grouped by YYYY-MM)
    monthly_map: Dict[str, Dict[str, Any]] = {}
    top_products_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"name": "", "qty": 0.0, "revenue": 0.0}
    )
    category_map: Dict[str, float] = defaultdict(float)

    for o in all_orders:
        od = o.created_at.date()
        dkey = od.isoformat()
        if dkey in daily_map:
            daily_map[dkey]["revenue"] = round(
                daily_map[dkey]["revenue"] + float(o.total_amount), 2
            )
            daily_map[dkey]["orders"] += 1

        for wb in weekly_buckets:
            if wb["start"] <= od <= wb["end"]:
                wb["revenue"] = round(wb["revenue"] + float(o.total_amount), 2)
                wb["orders"] += 1

        mkey = o.created_at.strftime("%Y-%m")
        if mkey not in monthly_map:
            monthly_map[mkey] = {
                "label": o.created_at.strftime("%b %Y"),
                "month": mkey,
                "revenue": 0.0,
                "orders": 0,
            }
        monthly_map[mkey]["revenue"] = round(
            monthly_map[mkey]["revenue"] + float(o.total_amount), 2
        )
        monthly_map[mkey]["orders"] += 1

        for it in o.items:
            tp = top_products_map[it.product_name]
            tp["name"] = it.product_name
            tp["qty"] = round(tp["qty"] + float(it.quantity), 2)
            tp["revenue"] = round(tp["revenue"] + float(it.line_total), 2)
            cat = product_cat_map.get(it.product_id, "Other")
            category_map[cat] = round(category_map[cat] + float(it.line_total), 2)

    top_products = sorted(
        top_products_map.values(), key=lambda x: x["revenue"], reverse=True
    )[:6]
    category_breakdown = [
        {"category": k, "revenue": round(v, 2)}
        for k, v in sorted(category_map.items(), key=lambda x: x[1], reverse=True)
    ]

    monthly_series = [monthly_map[k] for k in sorted(monthly_map.keys())]
    pending_orders = sum(1 for o in all_orders if o.status in ("pending", "confirmed"))
    total_inventory_value = round(
        sum(float(p.stock_qty) * float(p.cost_price or p.price) for p in products), 2
    )
    invoice_count = db.query(Invoice).count()
    chat_orders = sum(1 for o in all_orders if o.source == "chat")

    return {
        "kpis": {
            "today_sales": today_summary["revenue"],
            "today_orders": today_summary["order_count"],
            "week_sales": week_summary["revenue"],
            "month_sales": month_summary["revenue"],
            "month_orders": month_summary["order_count"],
            "low_stock_count": len(low_stock),
            "total_products": len(products),
            "pending_orders": pending_orders,
            "invoice_count": invoice_count,
            "inventory_value": total_inventory_value,
            "unpaid_amount": unpaid_report["total_unpaid_amount"],
            "total_unpaid_amount": unpaid_report["total_unpaid_amount"],
            "total_unpaid_count": unpaid_report["total_unpaid_count"],
            "today_unpaid_amount": unpaid_report["today_unpaid_amount"],
            "today_unpaid_count": unpaid_report["today_unpaid_count"],
            "chat_orders": chat_orders,
        },
        "charts": {
            "daily": list(daily_map.values()),
            "weekly": [
                {"label": w["label"], "revenue": w["revenue"], "orders": w["orders"]}
                for w in weekly_buckets
            ],
            "monthly": monthly_series,
            "top_products": top_products,
            "categories": category_breakdown,
        },
        "unpaid_report": unpaid_report,
        "daily_income": daily_income,
        "low_stock": [serialize_product(p) for p in low_stock],
        "recent_orders": [serialize_order(o) for o in all_orders[:8]],
    }


def get_top_products(db: Session, limit: int = 5) -> List[Dict[str, Any]]:
    orders = (
        db.query(Order)
        .options(joinedload(Order.items))
        .filter(Order.status != "cancelled")
        .all()
    )
    agg: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"name": "", "qty": 0.0, "revenue": 0.0}
    )
    for o in orders:
        for it in o.items:
            row = agg[it.product_name]
            row["name"] = it.product_name
            row["qty"] = round(row["qty"] + float(it.quantity), 2)
            row["revenue"] = round(row["revenue"] + float(it.line_total), 2)
    return sorted(agg.values(), key=lambda x: x["revenue"], reverse=True)[:limit]


def export_sales_csv(db: Session) -> str:
    orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .order_by(Order.created_at.desc())
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Order Number",
            "Invoice Number",
            "Date",
            "Customer Name",
            "Customer Phone",
            "Status",
            "Payment Status",
            "Source",
            "Item Count",
            "Subtotal",
            "GST Tax",
            "Discount",
            "Total Amount",
        ]
    )
    for o in orders:
        writer.writerow(
            [
                o.order_number,
                o.invoice.invoice_number if o.invoice else "",
                o.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                o.customer_name,
                o.customer_phone or "",
                o.status,
                o.payment_status,
                o.source,
                len(o.items),
                f"{o.subtotal:.2f}",
                f"{o.tax_amount:.2f}",
                f"{o.discount:.2f}",
                f"{o.total_amount:.2f}",
            ]
        )
    return output.getvalue()
