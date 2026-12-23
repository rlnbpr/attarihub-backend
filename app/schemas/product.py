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


class ProductAdminIn(BaseModel):
    """ورود ادمین برای ساخت/به‌روزرسانی محصول."""
    name: str = Field(min_length=1, max_length=255)
    price_toman: int = Field(gt=0)
    slug: str | None = Field(default=None, max_length=255)
    description: str = ""
    unit_label: str = ""
    image_url: str | None = None
    stock_quantity: int = Field(default=0, ge=0)
    sku: str | None = Field(default=None, max_length=80)
    category_name: str | None = None
    is_active: bool = True
    sort_order: int | None = None


class ProductAdminUpdateIn(BaseModel):
    """به‌روزرسانی جزئی؛ فیلدهای ارسال‌شده تغییر می‌شوند، بقیه دست‌نخورده."""
    name: str | None = Field(default=None, min_length=1, max_length=255)
    price_toman: int | None = Field(default=None, gt=0)
    slug: str | None = Field(default=None, max_length=255)
    description: str | None = None
    unit_label: str | None = None
    image_url: str | None = None
    stock_quantity: int | None = Field(default=None, ge=0)
    sku: str | None = Field(default=None, max_length=80)
    category_name: str | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class ShopSettingsOut(BaseModel):
    shipping_method: str = "postal"
    shipping_fee_toman: int
    card_to_card_number: str = ""
    card_to_card_owner_name: str = ""
    support_contact: str = ""
    bale_bot_url: str = ""
