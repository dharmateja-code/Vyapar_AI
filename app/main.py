import html
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.models import ChatMessage, Invoice, Order, Product
from app.schemas import (
    ChatRequest,
    OrderCreate,
    OrderUpdate,
    ProductCreate,
    ProductUpdate,
    ShopSettingsUpdate,
    StockAdjustRequest,
)
from app.seed import seed_database
from app.services import business, chatbot

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Multilingual AI-powered Business Management App for Indian MSMEs (Telugu, Hindi, English)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_home():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return HTMLResponse("<h1>VyaparAI API is running</h1><p>Visit <a href='/docs'>/docs</a></p>")
    return FileResponse(str(index_path))


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "database": settings.db_backend,
        "ai_engine": "gemini" if settings.GEMINI_API_KEY else "local_nlu",
        "gemini_model": settings.GEMINI_MODEL if settings.GEMINI_API_KEY else None,
    }


@app.get("/api/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    return business.get_dashboard_data(db)


@app.get("/api/unpaid")
def get_unpaid_orders(
    date: Optional[str] = Query(None, description="YYYY-MM-DD or 'all'"),
    db: Session = Depends(get_db),
):
    return business.get_unpaid_report(db, date)


@app.get("/api/analytics/daily-income")
def get_daily_income_endpoint(
    days: Optional[int] = Query(None, ge=1, le=365),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    return business.get_daily_income(db, days=days, start_date=start_date, end_date=end_date)


# -------------------- CHATBOT --------------------


@app.post("/api/chat")
def send_chat(req: ChatRequest, db: Session = Depends(get_db)):
    return chatbot.process_chat_message(db, req.message, req.language)


@app.get("/api/chat/history")
def get_chat_history(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    rows = (
        db.query(ChatMessage)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    rows = rows[-limit:]
    out = []
    for m in rows:
        payload = None
        if m.action_payload:
            try:
                payload = json.loads(m.action_payload)
            except json.JSONDecodeError:
                payload = None
        out.append(
            {
                "id": m.id,
                "role": m.role,
                "language": m.language,
                "content": m.content,
                "intent": m.intent,
                "action_type": m.action_type,
                "action_payload": payload,
                "created_at": m.created_at.isoformat(),
            }
        )
    return out


@app.delete("/api/chat/history")
def clear_chat_history(db: Session = Depends(get_db)):
    db.query(ChatMessage).delete()
    db.commit()
    return {"ok": True}


# -------------------- PRODUCTS / INVENTORY --------------------


@app.get("/api/products")
def list_products(
    search: Optional[str] = None,
    category: Optional[str] = None,
    low_stock_only: bool = False,
    db: Session = Depends(get_db),
):
    q = db.query(Product).filter(Product.is_active == True)
    if category and category != "All":
        q = q.filter(Product.category == category)
    products = q.order_by(Product.name_en.asc()).all()
    if search and search.strip():
        s = search.strip().lower()
        products = [
            p
            for p in products
            if s in p.name_en.lower()
            or s in (p.name_te or "").lower()
            or s in (p.name_hi or "").lower()
            or s in (p.aliases or "").lower()
            or s in p.sku.lower()
        ]
    if low_stock_only:
        products = [p for p in products if float(p.stock_qty) <= float(p.low_stock_threshold)]
    return [business.serialize_product(p) for p in products]


@app.post("/api/products", status_code=201)
def create_product(req: ProductCreate, db: Session = Depends(get_db)):
    sku = (req.sku or "").strip() or business.generate_sku(db, req.category)
    if db.query(Product).filter(Product.sku == sku).first():
        raise HTTPException(status_code=400, detail=f"SKU '{sku}' already exists.")
    prod = Product(
        sku=sku,
        name_en=req.name_en.strip(),
        name_te=req.name_te.strip(),
        name_hi=req.name_hi.strip(),
        aliases=req.aliases.strip(),
        category=req.category.strip() or "Groceries",
        unit=req.unit.strip() or "kg",
        price=req.price,
        cost_price=req.cost_price,
        stock_qty=req.stock_qty,
        low_stock_threshold=req.low_stock_threshold,
        gst_rate=req.gst_rate,
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return business.serialize_product(prod)


@app.put("/api/products/{product_id}")
def update_product(product_id: int, req: ProductUpdate, db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    data = req.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(prod, k, v)
    db.commit()
    db.refresh(prod)
    return business.serialize_product(prod)


@app.post("/api/products/{product_id}/stock")
def adjust_stock(product_id: int, req: StockAdjustRequest, db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    prod.stock_qty = round(max(0.0, float(prod.stock_qty) + float(req.delta)), 2)
    db.commit()
    db.refresh(prod)
    return business.serialize_product(prod)


@app.delete("/api/products/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    prod.is_active = False
    db.commit()
    return {"ok": True}


# -------------------- ORDERS --------------------


@app.get("/api/orders")
def list_orders(
    status: Optional[str] = None,
    payment_status: Optional[str] = None,
    date: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    q = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .order_by(Order.created_at.desc())
    )
    if status and status != "all":
        q = q.filter(Order.status == status)
    if payment_status and payment_status != "all":
        q = q.filter(Order.payment_status == payment_status)
    orders = q.all()
    if date and date.strip():
        d_clean = date.strip()
        orders = [o for o in orders if o.created_at.date().isoformat() == d_clean]
    if search and search.strip():
        s = search.strip().lower()
        orders = [
            o
            for o in orders
            if s in o.order_number.lower()
            or s in o.customer_name.lower()
            or s in (o.customer_phone or "").lower()
        ]
    return [business.serialize_order(o) for o in orders]


@app.post("/api/orders", status_code=201)
def create_order_endpoint(req: OrderCreate, db: Session = Depends(get_db)):
    try:
        order = business.create_order(
            db=db,
            customer_name=req.customer_name,
            items_input=[it.model_dump() for it in req.items],
            customer_phone=req.customer_phone,
            discount=req.discount,
            status=req.status,
            payment_status=req.payment_status,
            source="dashboard",
            auto_invoice=req.auto_invoice,
            notes=req.notes,
        )
        return business.serialize_order(order)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.patch("/api/orders/{order_id}")
def update_order_endpoint(order_id: int, req: OrderUpdate, db: Session = Depends(get_db)):
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    updated = business.update_order(db, order, status=req.status, payment_status=req.payment_status)
    return business.serialize_order(updated)


# -------------------- INVOICES --------------------


@app.get("/api/invoices")
def list_invoices(db: Session = Depends(get_db)):
    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.order).joinedload(Order.items))
        .order_by(Invoice.issued_at.desc())
        .all()
    )
    return [business.serialize_invoice(inv) for inv in invoices]


@app.post("/api/invoices/generate/{order_id}")
def generate_invoice_endpoint(order_id: int, db: Session = Depends(get_db)):
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.invoice))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    inv = business.generate_invoice_for_order(db, order)
    inv = (
        db.query(Invoice)
        .options(joinedload(Invoice.order).joinedload(Order.items))
        .filter(Invoice.id == inv.id)
        .first()
    )
    return business.serialize_invoice(inv)


@app.get("/api/invoices/{invoice_id}/print", response_class=HTMLResponse)
def print_invoice(invoice_id: int, db: Session = Depends(get_db)):
    inv = (
        db.query(Invoice)
        .options(joinedload(Invoice.order).joinedload(Order.items))
        .filter(Invoice.id == invoice_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    shop = business.get_shop_settings(db)
    sym = html.escape(shop.currency_symbol or "₹")
    items_html = ""
    for idx, it in enumerate(inv.order.items if inv.order else [], start=1):
        items_html += f"""
        <tr>
          <td>{idx}</td>
          <td>{html.escape(it.product_name)}</td>
          <td class="right">{it.quantity:g} {html.escape(it.unit)}</td>
          <td class="right">{sym}{it.unit_price:,.2f}</td>
          <td class="right">{it.gst_rate:.0f}%</td>
          <td class="right"><strong>{sym}{it.line_total:,.2f}</strong></td>
        </tr>"""
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Invoice {html.escape(inv.invoice_number)} — {html.escape(shop.shop_name)}</title>
<style>
  body {{ font-family: 'Segoe UI', 'Nirmala UI', system-ui, sans-serif; margin: 0; padding: 32px; background: #f4f6fb; color: #111827; }}
  .sheet {{ max-width: 780px; margin: 0 auto; background: #fff; padding: 40px; border-radius: 12px; box-shadow: 0 8px 30px rgba(15,23,42,0.08); }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f766e; padding-bottom: 20px; margin-bottom: 24px; }}
  .brand {{ font-size: 24px; font-weight: 800; color: #0f766e; margin: 0 0 6px; }}
  .muted {{ color: #64748b; font-size: 13px; line-height: 1.5; }}
  .inv-title {{ text-align: right; }}
  .inv-title h2 {{ margin: 0; font-size: 22px; letter-spacing: 0.04em; color: #1e293b; }}
  .meta {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 24px; background: #f8fafc; padding: 16px; border-radius: 8px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 24px; }}
  th {{ background: #f1f5f9; text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; color: #475569; padding: 10px 12px; border-bottom: 1px solid #cbd5e1; }}
  td {{ padding: 11px 12px; border-bottom: 1px solid #e2e8f0; font-size: 14px; }}
  .right {{ text-align: right; }}
  .totals {{ margin-left: auto; width: 290px; }}
  .totals div {{ display: flex; justify-content: space-between; padding: 6px 0; font-size: 14px; }}
  .totals .grand {{ border-top: 2px solid #0f172a; margin-top: 6px; padding-top: 10px; font-size: 18px; font-weight: 800; color: #0f766e; }}
  .actions {{ text-align: center; margin-top: 28px; }}
  .btn {{ background: #0f766e; color: #fff; border: none; padding: 10px 22px; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; }}
  .footer {{ margin-top: 32px; padding-top: 16px; border-top: 1px dashed #cbd5e1; text-align: center; font-size: 12px; color: #64748b; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ box-shadow: none; padding: 12px; }} .actions {{ display: none; }} }}
</style>
</head>
<body>
  <div class="sheet">
    <div class="header">
      <div>
        <h1 class="brand">{html.escape(shop.shop_name)}</h1>
        <div class="muted">
          {html.escape(shop.address)}<br/>
          Phone: {html.escape(shop.phone)}<br/>
          GSTIN: <strong>{html.escape(shop.gstin)}</strong>
        </div>
      </div>
      <div class="inv-title">
        <h2>TAX INVOICE</h2>
        <div class="muted">
          Invoice #: <strong>{html.escape(inv.invoice_number)}</strong><br/>
          Order #: {html.escape(inv.order.order_number if inv.order else '')}<br/>
          Date: {inv.issued_at.strftime('%d %b %Y, %I:%M %p')}
        </div>
      </div>
    </div>

    <div class="meta">
      <div>
        <div class="muted">BILL TO</div>
        <div style="font-size:16px;font-weight:700;margin-top:4px;">{html.escape(inv.customer_name)}</div>
        <div class="muted">{html.escape(inv.customer_phone or 'Walk-in Customer')}</div>
      </div>
      <div class="right">
        <div class="muted">PAYMENT STATUS</div>
        <div style="font-size:15px;font-weight:700;margin-top:4px;color:#0f766e;">
          {html.escape((inv.order.payment_status if inv.order else 'paid').upper())}
        </div>
        <div class="muted">Generated by VyaparAI</div>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Item Description</th>
          <th class="right">Qty</th>
          <th class="right">Rate</th>
          <th class="right">GST</th>
          <th class="right">Amount</th>
        </tr>
      </thead>
      <tbody>{items_html}</tbody>
    </table>

    <div class="totals">
      <div><span>Subtotal</span><span>{sym}{inv.subtotal:,.2f}</span></div>
      <div><span>GST Tax</span><span>{sym}{inv.tax_amount:,.2f}</span></div>
      <div><span>Discount</span><span>-{sym}{inv.discount:,.2f}</span></div>
      <div class="grand"><span>Total Payable</span><span>{sym}{inv.total_amount:,.2f}</span></div>
    </div>

    <div class="footer">
      Thank you for your business! / ధన్యవాదాలు! / धन्यवाद!<br/>
      This is a computer-generated GST invoice powered by VyaparAI.
    </div>

    <div class="actions">
      <button class="btn" onclick="window.print()">Print / Save as PDF</button>
    </div>
  </div>
</body>
</html>"""
    return HTMLResponse(content=doc)


# -------------------- EXPORT & SETTINGS --------------------


@app.get("/api/export/sales.csv")
def export_sales_csv(db: Session = Depends(get_db)):
    csv_data = business.export_sales_csv(db)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vyapar_ai_sales_export.csv"'},
    )


@app.get("/api/settings")
def get_settings_endpoint(db: Session = Depends(get_db)):
    s = business.get_shop_settings(db)
    return {
        "shop_name": s.shop_name,
        "owner_name": s.owner_name,
        "phone": s.phone,
        "address": s.address,
        "gstin": s.gstin,
        "currency_symbol": s.currency_symbol,
        "default_language": s.default_language,
        "plan_name": s.plan_name,
        "database_backend": settings.db_backend,
        "ai_engine": "Gemini API" if settings.GEMINI_API_KEY else "Built-in Offline NLU",
    }


@app.put("/api/settings")
def update_settings_endpoint(req: ShopSettingsUpdate, db: Session = Depends(get_db)):
    s = business.get_shop_settings(db)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return get_settings_endpoint(db)
