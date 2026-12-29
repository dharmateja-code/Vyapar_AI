from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    sku: Optional[str] = None
    name_en: str = Field(..., min_length=1, max_length=120)
    name_te: str = ""
    name_hi: str = ""
    aliases: str = ""
    category: str = "Groceries"
    unit: str = "kg"
    price: float = Field(..., gt=0)
    cost_price: float = Field(0.0, ge=0)
    stock_qty: float = Field(0.0, ge=0)
    low_stock_threshold: float = Field(10.0, ge=0)
    gst_rate: float = Field(5.0, ge=0, le=28)


class ProductUpdate(BaseModel):
    name_en: Optional[str] = None
    name_te: Optional[str] = None
    name_hi: Optional[str] = None
    aliases: Optional[str] = None
    category: Optional[str] = None
    unit: Optional[str] = None
    price: Optional[float] = Field(None, gt=0)
    cost_price: Optional[float] = Field(None, ge=0)
    stock_qty: Optional[float] = Field(None, ge=0)
    low_stock_threshold: Optional[float] = Field(None, ge=0)
    gst_rate: Optional[float] = Field(None, ge=0, le=28)
    is_active: Optional[bool] = None


class StockAdjustRequest(BaseModel):
    delta: float


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: float = Field(..., gt=0)


class OrderCreate(BaseModel):
    customer_name: str = "Walk-in Customer"
    customer_phone: Optional[str] = None
    items: List[OrderItemCreate] = Field(..., min_length=1)
    discount: float = Field(0.0, ge=0)
    status: str = "completed"
    payment_status: str = "paid"
    auto_invoice: bool = True
    notes: str = ""


class OrderUpdate(BaseModel):
    status: Optional[str] = None
    payment_status: Optional[str] = None


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    language: str = "auto"  # auto, en, te, hi


class ChatResponse(BaseModel):
    id: int
    role: str
    language: str
    content: str
    intent: Optional[str] = None
    action_type: Optional[str] = None
    action_payload: Optional[Any] = None
    engine: str = "local"
    created_at: datetime


class ShopSettingsUpdate(BaseModel):
    shop_name: Optional[str] = None
    owner_name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    gstin: Optional[str] = None
    currency_symbol: Optional[str] = None
    default_language: Optional[str] = None
    plan_name: Optional[str] = None
