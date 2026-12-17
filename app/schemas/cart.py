from pydantic import BaseModel, Field


class CartItemIn(BaseModel):
    product_slug: str | None = None
    product_id: int | None = None
    quantity: int = Field(default=1, ge=1)


class CartItemPatchIn(BaseModel):
    quantity: int = Field(ge=0)


class CartItemOut(BaseModel):
    product_id: int
    slug: str
    name: str
    unit_label: str
    unit_price_toman: int
    quantity: int
    total_price_toman: int


class CartOut(BaseModel):
    items: list[CartItemOut] = []
    subtotal_toman: int = 0
