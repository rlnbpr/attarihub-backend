from datetime import datetime

from pydantic import BaseModel, Field


class OrderItemIn(BaseModel):
    product_slug: str | None = None
    product_id: int | None = None
    quantity: int = Field(ge=1)


class ShippingAddressIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    address: str = Field(min_length=10, max_length=1000)
    postal_code: str | None = None


class OrderCreateIn(BaseModel):
    # اگر items خالی باشد از سبد خرید مشتری استفاده می‌شود
    items: list[OrderItemIn] = []
    shipping_address: ShippingAddressIn
    customer_notes: str | None = None


class PaymentReceiptIn(BaseModel):
    tracking_code: str = Field(min_length=3, max_length=255)
    receipt_note: str | None = None


class PaymentOut(BaseModel):
    id: int
    amount_toman: int
    method: str
    tracking_code: str | None = None
    receipt_file_id: str | None = None
    status: str
    rejection_reason: str | None = None
    created_at: datetime | None = None


class OrderItemOut(BaseModel):
    product_id: int
    sku: str
    name: str
    unit_label: str
    unit_price_toman: int
    quantity: int
    total_price_toman: int


class OrderOut(BaseModel):
    order_number: str
    channel: str
    status: str
    payment_status: str
    subtotal_toman: int
    shipping_total_toman: int
    grand_total_toman: int
    shipping_method: str
    shipping_address: dict
    tracking_code: str | None = None
    payment_method: str
    customer_notes: str | None = None
    items: list[OrderItemOut] = []
    payments: list[PaymentOut] = []
    created_at: datetime | None = None
    paid_at: datetime | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None


class OrderSummaryOut(BaseModel):
    order_number: str
    channel: str
    status: str
    payment_status: str
    grand_total_toman: int
    shipping_total_toman: int
    created_at: datetime | None = None
