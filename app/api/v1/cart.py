from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_tenant
from app.db.session import get_db
from app.models import Customer, Tenant
from app.schemas.cart import CartItemIn, CartItemPatchIn, CartItemOut, CartOut
from app.services import cart_service

router = APIRouter(prefix="/cart", tags=["cart"])


def _cart_out(db: Session, tenant_id: int, customer_id: int) -> CartOut:
    lines = cart_service.cart_lines(db, tenant_id, customer_id)
    items = [
        CartItemOut(
            product_id=p.id,
            slug=p.slug,
            name=p.name,
            unit_label=p.unit_label,
            unit_price_toman=p.price_toman,
            quantity=qty,
            total_price_toman=p.price_toman * qty,
        )
        for p, qty in lines
    ]
    return CartOut(items=items, subtotal_toman=cart_service.cart_subtotal(lines))


@router.get("", response_model=CartOut)
def get_cart(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
             customer: Customer = Depends(get_current_customer)):
    return _cart_out(db, tenant.id, customer.id)


@router.post("/items", response_model=CartOut)
def add_item(payload: CartItemIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
             customer: Customer = Depends(get_current_customer)):
    try:
        product = cart_service.resolve_product(db, tenant.id, payload.product_slug, payload.product_id)
        cart_service.add_item(db, tenant, customer, product, payload.quantity)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _cart_out(db, tenant.id, customer.id)


@router.patch("/items/{product_id}", response_model=CartOut)
def patch_item(product_id: int, payload: CartItemPatchIn, db: Session = Depends(get_db),
               tenant: Tenant = Depends(get_tenant), customer: Customer = Depends(get_current_customer)):
    try:
        cart_service.set_quantity(db, tenant, customer, product_id, payload.quantity)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _cart_out(db, tenant.id, customer.id)


@router.delete("/items/{product_id}", response_model=CartOut)
def delete_item(product_id: int, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
                customer: Customer = Depends(get_current_customer)):
    cart_service.remove_item(db, tenant.id, customer.id, product_id)
    return _cart_out(db, tenant.id, customer.id)
