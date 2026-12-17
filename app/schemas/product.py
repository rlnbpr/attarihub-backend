from pydantic import BaseModel, Field


class ProductPublicOut(BaseModel):
    """خروجی مشتری — بدون tenant_id و بدون عدد دقیق موجودی (فقط دسترس‌پذیری)."""

    id: int
    name: str
    slug: str
    description: str
    unit_label: str
    price_toman: int
    image_url: str | None = None
    is_available: bool


class ProductAdminOut(ProductPublicOut):
    sku: str
    stock_quantity: int
    is_active: bool
    is_deleted: bool
    sort_order: int


class ShopSettingsOut(BaseModel):
    shipping_method: str = "postal"
    shipping_fee_toman: int
    card_to_card_number: str = ""
    card_to_card_owner_name: str = ""
    support_contact: str = ""
    bale_bot_url: str = ""
