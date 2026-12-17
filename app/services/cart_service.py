from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cart, CartItem, Customer, Product, Tenant
from app.services import catalog_service


def get_or_create_cart(db: Session, tenant_id: int, customer_id: int) -> Cart:
    cart = db.scalar(
        select(Cart).where(Cart.tenant_id == tenant_id, Cart.customer_id == customer_id)
    )
    if cart is None:
        cart = Cart(tenant_id=tenant_id, customer_id=customer_id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def _validate_product(product: Product | None, quantity: int) -> Product:
    if product is None:
        raise ValueError("محصول یافت نشد")
    if product.is_deleted or not product.is_active:
        raise ValueError("این محصول در دسترس نیست")
    if quantity < 1:
        raise ValueError("تعداد باید حداقل ۱ باشد")
    if quantity > product.stock_quantity:
        raise ValueError("تعداد درخواستی بیش از موجودی محصول است")
    return product


def add_item(db: Session, tenant: Tenant, customer: Customer, product: Product, quantity: int = 1) -> Cart:
    cart = get_or_create_cart(db, tenant.id, customer.id)
    existing = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
    )
    new_qty = (existing.quantity if existing else 0) + quantity
    _validate_product(product, new_qty)
    if existing:
        existing.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=quantity))
    db.commit()
    db.refresh(cart)
    return cart


def set_quantity(db: Session, tenant: Tenant, customer: Customer, product_id: int, quantity: int) -> Cart:
    cart = get_or_create_cart(db, tenant.id, customer.id)
    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id)
    )
    if item is None:
        raise ValueError("قلم سبد یافت نشد")
    if quantity == 0:
        db.delete(item)
        db.commit()
        return cart
    product = db.get(Product, product_id)
    _validate_product(product, quantity)
    item.quantity = quantity
    db.commit()
    db.refresh(cart)
    return cart


def remove_item(db: Session, tenant_id: int, customer_id: int, product_id: int) -> None:
    cart = get_or_create_cart(db, tenant_id, customer_id)
    item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id)
    )
    if item is not None:
        db.delete(item)
        db.commit()


def clear_cart(db: Session, tenant_id: int, customer_id: int) -> None:
    cart = db.scalar(
        select(Cart).where(Cart.tenant_id == tenant_id, Cart.customer_id == customer_id)
    )
    if cart is None:
        return
    for item in list(cart.items):
        db.delete(item)
    db.commit()


def cart_lines(db: Session, tenant_id: int, customer_id: int) -> list[tuple[Product, int]]:
    cart = get_or_create_cart(db, tenant_id, customer_id)
    lines: list[tuple[Product, int]] = []
    for item in cart.items:
        product = db.get(Product, item.product_id)
        if product is not None and not product.is_deleted:
            lines.append((product, item.quantity))
    return lines


def cart_subtotal(lines: list[tuple[Product, int]]) -> int:
    return sum(p.price_toman * q for p, q in lines)


def resolve_product(db: Session, tenant_id: int, product_slug: str | None, product_id: int | None) -> Product:
    if product_slug:
        product = catalog_service.get_product_by_slug(db, tenant_id, product_slug)
    elif product_id:
        product = catalog_service.get_product_by_id(db, tenant_id, product_id)
    else:
        product = None
    if product is None:
        raise ValueError("محصول یافت نشد")
    return product
