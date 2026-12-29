import json
import random
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models import (
    ChatMessage,
    Customer,
    Invoice,
    Order,
    OrderItem,
    Product,
    ShopSettings,
)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


SEED_PRODUCTS = [
    {
        "sku": "GRC-101",
        "name_en": "Basmati Rice",
        "name_te": "బాస్మతి బియ్యం",
        "name_hi": "बासमती चावल",
        "aliases": "rice,biyyam,chawal,basmati,బియ్యం,चावल",
        "category": "Grains & Rice",
        "unit": "kg",
        "price": 110.0,
        "cost_price": 88.0,
        "stock_qty": 48.0,
        "low_stock_threshold": 15.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "GRC-102",
        "name_en": "Sona Masoori Rice",
        "name_te": "సోనా మసూరి బియ్యం",
        "name_hi": "सोना मसूरी चावल",
        "aliases": "sona masoori,sona rice,masoori,సోనా",
        "category": "Grains & Rice",
        "unit": "kg",
        "price": 62.0,
        "cost_price": 50.0,
        "stock_qty": 12.0,
        "low_stock_threshold": 20.0,
        "gst_rate": 0.0,
    },
    {
        "sku": "GRC-103",
        "name_en": "Toor Dal",
        "name_te": "కంది పప్పు",
        "name_hi": "अरहर दाल",
        "aliases": "dal,toor,kandi pappu,pappu,arhar,పప్పు,दाल",
        "category": "Pulses",
        "unit": "kg",
        "price": 165.0,
        "cost_price": 135.0,
        "stock_qty": 26.0,
        "low_stock_threshold": 10.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "GRC-104",
        "name_en": "Moong Dal",
        "name_te": "పెసర పప్పు",
        "name_hi": "मूंग दाल",
        "aliases": "moong,pesara pappu,moong dal",
        "category": "Pulses",
        "unit": "kg",
        "price": 125.0,
        "cost_price": 102.0,
        "stock_qty": 8.0,
        "low_stock_threshold": 10.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "GRC-105",
        "name_en": "Sunflower Oil",
        "name_te": "సన్‌ఫ్లవర్ నూనె",
        "name_hi": "सूरजमुखी तेल",
        "aliases": "oil,nune,tel,sunflower,cooking oil,నూనె,तेल",
        "category": "Oils & Ghee",
        "unit": "L",
        "price": 145.0,
        "cost_price": 122.0,
        "stock_qty": 7.0,
        "low_stock_threshold": 12.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "GRC-106",
        "name_en": "Sugar",
        "name_te": "చక్కెర",
        "name_hi": "चीनी",
        "aliases": "sugar,chekkera,panchadara,cheeni,shakkar,చక్కెర,పంచదార,चीनी,शक्कर",
        "category": "Essentials",
        "unit": "kg",
        "price": 46.0,
        "cost_price": 39.0,
        "stock_qty": 40.0,
        "low_stock_threshold": 15.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "GRC-107",
        "name_en": "Wheat Flour (Atta)",
        "name_te": "గోధుమ పిండి",
        "name_hi": "गेहूं का आटा",
        "aliases": "atta,wheat,flour,godhuma pindi,gehun,aata,పిండి,आटा",
        "category": "Grains & Rice",
        "unit": "kg",
        "price": 52.0,
        "cost_price": 42.0,
        "stock_qty": 34.0,
        "low_stock_threshold": 12.0,
        "gst_rate": 0.0,
    },
    {
        "sku": "DRY-201",
        "name_en": "Fresh Milk",
        "name_te": "పాలు",
        "name_hi": "दूध",
        "aliases": "milk,paalu,palu,doodh,dudh,పాలు,दूध",
        "category": "Dairy",
        "unit": "L",
        "price": 64.0,
        "cost_price": 54.0,
        "stock_qty": 18.0,
        "low_stock_threshold": 10.0,
        "gst_rate": 0.0,
    },
    {
        "sku": "DRY-202",
        "name_en": "Cow Ghee",
        "name_te": "ఆవు నెయ్యి",
        "name_hi": "गाय का घी",
        "aliases": "ghee,neyyi,desi ghee,నెయ్యి,घी",
        "category": "Oils & Ghee",
        "unit": "pcs",
        "price": 320.0,
        "cost_price": 265.0,
        "stock_qty": 5.0,
        "low_stock_threshold": 8.0,
        "gst_rate": 12.0,
    },
    {
        "sku": "BEV-301",
        "name_en": "Tea Powder",
        "name_te": "టీ పొడి",
        "name_hi": "चाय पत्ती",
        "aliases": "tea,chai,tea powder,tea podi,chai patti,టీ,చాయ్,चाय",
        "category": "Beverages",
        "unit": "pack",
        "price": 140.0,
        "cost_price": 112.0,
        "stock_qty": 22.0,
        "low_stock_threshold": 8.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "BEV-302",
        "name_en": "Filter Coffee",
        "name_te": "కాఫీ పొడి",
        "name_hi": "कॉफी पाउडर",
        "aliases": "coffee,kaapi,coffee podi,కాఫీ,कॉफी",
        "category": "Beverages",
        "unit": "pack",
        "price": 185.0,
        "cost_price": 150.0,
        "stock_qty": 14.0,
        "low_stock_threshold": 6.0,
        "gst_rate": 12.0,
    },
    {
        "sku": "SPC-401",
        "name_en": "Red Chilli Powder",
        "name_te": "కారం పొడి",
        "name_hi": "लाल मिर्च पाउडर",
        "aliases": "chilli,karam,mirch,mirchi,కారం,मिर्च",
        "category": "Spices",
        "unit": "pack",
        "price": 95.0,
        "cost_price": 72.0,
        "stock_qty": 19.0,
        "low_stock_threshold": 8.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "SPC-402",
        "name_en": "Turmeric Powder",
        "name_te": "పసుపు",
        "name_hi": "हल्दी पाउडर",
        "aliases": "turmeric,pasupu,haldi,పసుపు,हल्दी",
        "category": "Spices",
        "unit": "pack",
        "price": 68.0,
        "cost_price": 50.0,
        "stock_qty": 24.0,
        "low_stock_threshold": 8.0,
        "gst_rate": 5.0,
    },
    {
        "sku": "ESS-501",
        "name_en": "Iodized Salt",
        "name_te": "ఉప్పు",
        "name_hi": "नमक",
        "aliases": "salt,uppu,namak,ఉప్పు,नमक",
        "category": "Essentials",
        "unit": "kg",
        "price": 28.0,
        "cost_price": 21.0,
        "stock_qty": 55.0,
        "low_stock_threshold": 15.0,
        "gst_rate": 0.0,
    },
    {
        "sku": "HPC-601",
        "name_en": "Bath Soap",
        "name_te": "స్నానపు సబ్బు",
        "name_hi": "नहाने का साबुन",
        "aliases": "soap,sabbu,sabun,సబ్బు,साबुन",
        "category": "Personal Care",
        "unit": "pcs",
        "price": 42.0,
        "cost_price": 32.0,
        "stock_qty": 36.0,
        "low_stock_threshold": 12.0,
        "gst_rate": 18.0,
    },
    {
        "sku": "HPC-602",
        "name_en": "Detergent Powder",
        "name_te": "వాషింగ్ పౌడర్",
        "name_hi": "डिटर्जेंट पाउडर",
        "aliases": "detergent,surf,washing powder,sarf,సర్ఫ్,सर्फ",
        "category": "Home Care",
        "unit": "kg",
        "price": 135.0,
        "cost_price": 108.0,
        "stock_qty": 6.0,
        "low_stock_threshold": 10.0,
        "gst_rate": 18.0,
    },
]

SEED_CUSTOMERS = [
    ("Ramesh Kumar", "+91 98481 11223", "te"),
    ("Lakshmi Devi", "+91 98482 22334", "te"),
    ("Priya Sharma", "+91 98765 33445", "hi"),
    ("Suresh Reddy", "+91 99123 44556", "en"),
    ("Anita Verma", "+91 97001 55667", "hi"),
    ("Karthik Rao", "+91 96521 66778", "en"),
]


def seed_database(db: Session) -> None:
    if db.query(ShopSettings).count() == 0:
        db.add(ShopSettings())
        db.commit()

    if db.query(Product).count() > 0:
        return

    rng = random.Random(42)
    products = []
    for data in SEED_PRODUCTS:
        p = Product(**data)
        db.add(p)
        products.append(p)
    db.flush()

    customers = []
    for name, phone, lang in SEED_CUSTOMERS:
        c = Customer(name=name, phone=phone, preferred_lang=lang)
        db.add(c)
        customers.append(c)
    db.flush()

    now = utcnow_naive()
    order_seq = 1001

    # Seed 30 days of historical orders so daily/weekly/monthly charts shine
    for days_ago in range(29, -1, -1):
        day_base = now - timedelta(days=days_ago)
        if days_ago == 0:
            order_count = 4  # clear, lively "today" numbers
        elif days_ago <= 6:
            order_count = rng.randint(2, 4)
        else:
            order_count = rng.randint(1, 3)

        for j in range(order_count):
            customer = rng.choice(customers)
            hour = min(20, 8 + j * 2 + rng.randint(0, 1))
            if days_ago == 0:
                created_at = now - timedelta(minutes=(order_count - j) * 35)
            else:
                created_at = day_base.replace(
                    hour=hour,
                    minute=rng.randint(5, 55),
                    second=rng.randint(0, 50),
                )

            selected = rng.sample(products, k=rng.randint(2, 4))
            subtotal = 0.0
            tax_amount = 0.0
            items = []

            for prod in selected:
                qty = float(rng.choice([1, 1, 2, 2, 3]))
                base_line = round(prod.price * qty, 2)
                line_tax = round(base_line * (prod.gst_rate / 100.0), 2)
                subtotal += base_line
                tax_amount += line_tax
                items.append(
                    OrderItem(
                        product_id=prod.id,
                        product_name=prod.name_en,
                        quantity=qty,
                        unit=prod.unit,
                        unit_price=prod.price,
                        gst_rate=prod.gst_rate,
                        line_total=round(base_line + line_tax, 2),
                    )
                )

            subtotal = round(subtotal, 2)
            tax_amount = round(tax_amount, 2)
            total = round(subtotal + tax_amount, 2)
            is_recent_pending = days_ago == 0 and j == order_count - 1
            status = "pending" if is_recent_pending else "completed"
            payment_status = "unpaid" if is_recent_pending else rng.choices(["paid", "unpaid"], weights=[88, 12])[0]
            source = rng.choices(["chat", "dashboard"], weights=[45, 55])[0]

            order_num = f"ORD-{order_seq}"
            inv_num = f"INV-{order_seq}"
            order_seq += 1

            order = Order(
                order_number=order_num,
                customer_id=customer.id,
                customer_name=customer.name,
                customer_phone=customer.phone,
                status=status,
                payment_status=payment_status,
                subtotal=subtotal,
                tax_amount=tax_amount,
                discount=0.0,
                total_amount=total,
                source=source,
                notes="Created via VyaparAI demo seed",
                created_at=created_at,
                items=items,
            )
            db.add(order)
            db.flush()

            if status == "completed":
                invoice = Invoice(
                    invoice_number=inv_num,
                    order_id=order.id,
                    customer_name=order.customer_name,
                    customer_phone=order.customer_phone,
                    subtotal=subtotal,
                    tax_amount=tax_amount,
                    discount=0.0,
                    total_amount=total,
                    issued_at=created_at + timedelta(minutes=2),
                )
                db.add(invoice)

    # Seed friendly multilingual welcome message
    welcome = ChatMessage(
        role="assistant",
        language="en",
        content=(
            "Welcome to VyaparAI! Ask me anything or run daily shop tasks in "
            "Telugu (తెలుగు), Hindi (हिन्दी), or English.\n\n"
            "Try clicking a quick prompt below, or type:\n"
            "• \"ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?\"\n"
            "• \"आज कितनी बिक्री हुई?\"\n"
            "• \"Add order: 2 Rice, 1 Sugar for Ramesh\""
        ),
        intent="welcome",
        action_type="welcome",
        action_payload=json.dumps(
            {
                "suggestions": [
                    {"lang": "te", "text": "ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?"},
                    {"lang": "hi", "text": "आज कितनी बिक्री हुई?"},
                    {"lang": "en", "text": "Show low stock items"},
                    {"lang": "en", "text": "Add order: 2 Basmati Rice, 1 Sugar for Ramesh"},
                ]
            },
            ensure_ascii=False,
        ),
    )
    db.add(welcome)
    db.commit()
