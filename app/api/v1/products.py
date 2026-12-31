from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_admin_customer, get_tenant
from app.db.session import get_db
from app.models import Customer, Product, Tenant
from app.schemas.product import (
    ProductAdminIn,
    ProductAdminOut,
    ProductAdminUpdateIn,
    ProductPublicOut,
    ShopSettingsOut,
)
from app.services import catalog_service, image_service
from app.services.tenant_service import shop_settings

_product_count_cache: dict[int, int] = {}
_product_count_lock = threading.Lock()

router = APIRouter(tags=["health", "shop"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "AttariHub"}


@router.get("/products", response_model=list[ProductPublicOut])
def list_products(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    stmt = (
        select(Product)
        .where(
            Product.tenant_id == tenant.id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
        .order_by(Product.sort_order, Product.id)
    )
    products = list(db.scalars(stmt))
    products = products[skip : skip + limit] if limit is not None else products[skip:]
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


@router.get("/products/admin", response_model=list[ProductAdminOut], dependencies=[Depends(get_admin_customer)])
def list_all_products_admin(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    products = catalog_service.list_all_products(db, tenant.id)
    return [_product_to_admin_out(p) for p in products]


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


@router.get("/products/newest", response_model=list[ProductPublicOut])
def newest_products(
    limit: int = 4,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    stmt = (
        select(Product)
        .where(
            Product.tenant_id == tenant.id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
        .order_by(Product.created_at.desc(), Product.id.desc())
        .limit(limit)
    )
    products = list(db.scalars(stmt))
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


@router.get("/products/count", response_model=dict)
def products_count(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    with _product_count_lock:
        cached = _product_count_cache.get(tenant.id)
    if cached is not None:
        return {"count": cached}
    count = db.scalar(
        select(func.count()).select_from(Product).where(
            Product.tenant_id == tenant.id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
    ) or 0
    with _product_count_lock:
        _product_count_cache[tenant.id] = count
    return {"count": count}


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


def _product_to_admin_out(p: Product) -> ProductAdminOut:
    return ProductAdminOut(
        id=p.id,
        name=p.name,
        slug=p.slug,
        description=p.description,
        unit_label=p.unit_label,
        price_toman=p.price_toman,
        image_url=p.image_url,
        is_available=p.stock_quantity > 0,
        sku=p.sku,
        stock_quantity=p.stock_quantity,
        is_active=p.is_active,
        is_deleted=p.is_deleted,
        sort_order=p.sort_order,
    )


@router.post(
    "/products",
    response_model=ProductAdminOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_admin_customer)],
)
async def admin_create_product(
    name: Annotated[str, Form(min_length=1, max_length=255)],
    price_toman: Annotated[int, Form(gt=0)],
    unit_label: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    stock_quantity: Annotated[int, Form(ge=0)] = 0,
    sku: Annotated[str | None, Form(max_length=80)] = None,
    slug: Annotated[str | None, Form(max_length=255)] = None,
    category_name: Annotated[str | None, Form()] = None,
    is_active: Annotated[str | None, Form()] = None,
    sort_order: Annotated[int | None, Form()] = None,
    image_url: Annotated[str | None, Form(max_length=1024)] = None,
    image: Annotated[UploadFile | None, File()] = None,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """محصول جدید بسازد (فقط ادمین).

    اگر فایل `image` ارسال شود، در پوشه CDN (/opt/source/cdn) ذخیره و نام فایل
    در image_url ذخیره می‌شود؛ در غیر این صورت از فیلد متنی image_url استفاده می‌شود.
    """
    is_active_bool = (is_active or "true").lower() in ("true", "1", "yes", "on")
    stored_image: str | None = image_url
    if image is not None:
        filename = image_service.save_product_image(image)
        stored_image = filename  # نام فایل در دیتابیس

    product = catalog_service.create_product(
        db,
        name=name,
        price_toman=price_toman,
        unit_label=unit_label,
        description=description,
        image_url=stored_image,
        stock_quantity=stock_quantity,
        tenant=tenant,
        sku=sku,
        slug=slug,
        category_name=category_name,
        sort_order=sort_order,
        is_active=is_active_bool,
        admin_bale_id=str(admin.id),
    )
    _product_count_cache.pop(tenant.id, None)
    return _product_to_admin_out(product)


@router.post(
    "/products/json",
    response_model=ProductAdminOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_admin_customer)],
)
def admin_create_product_json(
    payload: ProductAdminIn,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """ساخت محصول با JSON (بدون آپلود فایل؛ image_url می‌تواند مسیر/URL باشد)."""
    product = catalog_service.create_product(
        db,
        name=payload.name,
        price_toman=payload.price_toman,
        unit_label=payload.unit_label,
        description=payload.description,
        image_url=payload.image_url,
        stock_quantity=payload.stock_quantity,
        tenant=tenant,
        sku=payload.sku,
        slug=payload.slug,
        category_name=payload.category_name,
        sort_order=payload.sort_order,
        admin_bale_id=str(admin.id),
    )
    _product_count_cache.pop(tenant.id, None)
    return _product_to_admin_out(product)


@router.post(
    "/products/{product_id}/image",
    response_model=ProductAdminOut,
    dependencies=[Depends(get_admin_customer)],
)
async def admin_upload_product_image(
    product_id: int,
    image: Annotated[UploadFile, File()],
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """جایگزینی تصویر یک محصول با آپلود فایل (فقط ادمین)."""
    product = db.get(Product, product_id)
    if product is None or product.tenant_id != tenant.id or product.is_deleted:
        raise HTTPException(status_code=404, detail="محصول یافت نشد")
    old_image = product.image_url
    filename = image_service.save_product_image(image)
    catalog_service.update_image(db, product, filename, admin_bale_id=str(admin.id))
    if old_image and old_image != filename:
        image_service.delete_product_image(old_image)
    return _product_to_admin_out(product)


@router.put("/products/{product_id}", response_model=ProductAdminOut, dependencies=[Depends(get_admin_customer)])
def admin_update_product(
    product_id: int,
    payload: ProductAdminUpdateIn,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """به‌روزرسانی جزئی محصول (فقط ادمین). فیلدهای ارسال‌شده تغییر می‌کنند."""
    product = db.get(Product, product_id)
    if product is None or product.tenant_id != tenant.id or product.is_deleted:
        raise HTTPException(status_code=404, detail="محصول یافت نشد")
    updated = catalog_service.update_product(
        db,
        product,
        name=payload.name,
        price_toman=payload.price_toman,
        slug=payload.slug,
        description=payload.description,
        unit_label=payload.unit_label,
        image_url=payload.image_url,
        stock_quantity=payload.stock_quantity,
        category_name=payload.category_name,
        is_active=payload.is_active,
        sort_order=payload.sort_order,
        admin_bale_id=str(admin.id),
    )
    return _product_to_admin_out(updated)


@router.patch("/products/{product_id}", response_model=ProductAdminOut, dependencies=[Depends(get_admin_customer)])
def admin_partial_update_product(
    product_id: int,
    payload: ProductAdminUpdateIn,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """همان PUT با همان مدل (برای مخفی‌سازی/فعال‌سازی سریع)."""
    return admin_update_product(product_id, payload, db, tenant, admin)


@router.delete("/products/{product_id}", response_model=ProductAdminOut, dependencies=[Depends(get_admin_customer)])
def admin_soft_delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    admin: Customer = Depends(get_admin_customer),
):
    """حذف منطقی محصول (فقط ادمین)."""
    product = db.get(Product, product_id)
    if product is None or product.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="محصول یافت نشد")
    updated = catalog_service.soft_delete(db, product, admin_bale_id=str(admin.id))
    return _product_to_admin_out(updated)
