from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Tenant
from app.api.deps import get_tenant
from app.schemas.product import ProductPublicOut, ShopSettingsOut
from app.services import catalog_service
from app.services.tenant_service import shop_settings

router = APIRouter(tags=["health", "shop"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "AttariHub"}


@router.get("/products", response_model=list[ProductPublicOut])
def list_products(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    products = catalog_service.list_active_products(db, tenant.id)
    return [
        ProductPublicOut(
            id=p.id,
            name=p.name,
            slug=p.slug,
            description=p.description,
            unit_label=p.unit_label,
            price_toman=p.price_toman,
            image_url=p.image_url,
            is_available=p.stock_quantity > 0,
        )
        for p in products
    ]


@router.get("/products/search", response_model=list[ProductPublicOut])
def search_products(
    q: str,
    limit: int | None = None,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    """جست‌وجوی محصولات در نام و توضیحات با SQL LIKE.

    Query params:
      q     - عبارت جست‌وجو (نام یا توضیحات)
      limit - حداکثر تعداد نتایج (اختیاری)
    """
    results = catalog_service.search_products(db, tenant.id, q, limit=limit)
    return [
        ProductPublicOut(
            id=p.id,
            name=p.name,
            slug=p.slug,
            description=p.description,
            unit_label=p.unit_label,
            price_toman=p.price_toman,
            image_url=p.image_url,
            is_available=p.stock_quantity > 0,
        )
        for p in results
    ]


@router.get("/products/{slug}", response_model=ProductPublicOut)
def get_product(slug: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    from fastapi import HTTPException

    product = catalog_service.get_product_by_slug(db, tenant.id, slug)
    if product is None:
        raise HTTPException(status_code=404, detail="محصول یافت نشد")
    return ProductPublicOut(
        id=product.id,
        name=product.name,
        slug=product.slug,
        description=product.description,
        unit_label=product.unit_label,
        price_toman=product.price_toman,
        image_url=product.image_url,
        is_available=product.stock_quantity > 0,
    )


@router.get("/shop/settings", response_model=ShopSettingsOut)
def get_shop_settings(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    data = shop_settings(db, tenant)
    return ShopSettingsOut(**data)
