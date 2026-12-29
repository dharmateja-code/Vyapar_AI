from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ShopSettings(Base):
    __tablename__ = "shop_settings"

    id = Column(Integer, primary_key=True, index=True)
    shop_name = Column(String(150), default="Sri Lakshmi Kirana & General Store")
    owner_name = Column(String(100), default="Venkateshwar Rao")
    phone = Column(String(30), default="+91 98480 12345")
    address = Column(String(255), default="Plot 14, Madhapur Main Road, Hyderabad, Telangana 500081")
    gstin = Column(String(30), default="36ABCDE1234F1Z5")
    currency_symbol = Column(String(10), default="₹")
    default_language = Column(String(10), default="auto")
    plan_name = Column(String(50), default="Growth (₹599/mo)")
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String(40), unique=True, index=True, nullable=False)
    name_en = Column(String(120), nullable=False, index=True)
    name_te = Column(String(120), nullable=False, default="")
    name_hi = Column(String(120), nullable=False, default="")
    aliases = Column(Text, default="")
    category = Column(String(80), nullable=False, default="Groceries")
    unit = Column(String(30), nullable=False, default="kg")
    price = Column(Float, nullable=False)
    cost_price = Column(Float, nullable=False, default=0.0)
    stock_qty = Column(Float, nullable=False, default=0.0)
    low_stock_threshold = Column(Float, nullable=False, default=10.0)
    gst_rate = Column(Float, nullable=False, default=5.0)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    order_items = relationship("OrderItem", back_populates="product")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    phone = Column(String(30), nullable=True)
    preferred_lang = Column(String(10), default="en")
    created_at = Column(DateTime, default=utcnow, nullable=False)

    orders = relationship("Order", back_populates="customer")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String(40), unique=True, index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    customer_name = Column(String(120), nullable=False, default="Walk-in Customer")
    customer_phone = Column(String(30), nullable=True)
    status = Column(String(30), nullable=False, default="completed")  # pending, confirmed, completed, cancelled
    payment_status = Column(String(30), nullable=False, default="paid")  # paid, unpaid
    subtotal = Column(Float, nullable=False, default=0.0)
    tax_amount = Column(Float, nullable=False, default=0.0)
    discount = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False, default=0.0)
    source = Column(String(20), nullable=False, default="dashboard")  # chat, dashboard
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)

    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    invoice = relationship("Invoice", back_populates="order", uselist=False, cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    product_name = Column(String(150), nullable=False)
    quantity = Column(Float, nullable=False)
    unit = Column(String(30), nullable=False, default="pcs")
    unit_price = Column(Float, nullable=False)
    gst_rate = Column(Float, nullable=False, default=0.0)
    line_total = Column(Float, nullable=False)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String(40), unique=True, index=True, nullable=False)
    order_id = Column(Integer, ForeignKey("orders.id"), unique=True, nullable=False)
    customer_name = Column(String(120), nullable=False)
    customer_phone = Column(String(30), nullable=True)
    subtotal = Column(Float, nullable=False)
    tax_amount = Column(Float, nullable=False)
    discount = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False)
    issued_at = Column(DateTime, default=utcnow, nullable=False)

    order = relationship("Order", back_populates="invoice")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String(20), nullable=False)  # user, assistant
    language = Column(String(10), nullable=False, default="en")  # en, te, hi
    content = Column(Text, nullable=False)
    intent = Column(String(50), nullable=True)
    action_type = Column(String(50), nullable=True)
    action_payload = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
