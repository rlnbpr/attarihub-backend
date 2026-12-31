import json
import threading

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.utils import slugify
from app.models import AdminAuditLog, Product, Tenant
from app.services.tenant_service import get_default_tenant


def _audit(db: Session, tenant_id: int, admin_bale_id: str | None, action: str,
           entity_type: str, entity_id: str | None, details: dict) -> None:
    db.add(
        AdminAuditLog(
            tenant_id=tenant_id,
            admin_bale_id=admin_bale_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=json.dumps(details, ensure_ascii=False),
        )
    )


def list_newest_products(db: Session, tenant_id: int, limit: int = 4) -> list[Product]:
    return list(
        db.scalars(
            select(Product)
            .where(
                Product.tenant_id == tenant_id,
                Product.is_active.is_(True),
                Product.is_deleted.is_(False),
            )
            .order_by(Product.created_at.desc(), Product.id.desc())
            .limit(limit)
        )
    )
    stmt = (
        select(Product)
        .where(
            Product.tenant_id == tenant_id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
        .order_by(Product.sort_order, Product.id)
    )
    if skip:
        stmt = stmt.offset(skip)
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))


_product_count_cache: dict[int, int] = {}
_product_count_lock = threading.Lock()


def get_product_count(db: Session, tenant_id: int) -> int:
    with _product_count_lock:
        cached = _product_count_cache.get(tenant_id)
    if cached is not None:
        return cached
    count = db.scalar(
        select(func.count()).select_from(Product).where(
            Product.tenant_id == tenant_id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
    ) or 0
    with _product_count_lock:
        _product_count_cache[tenant_id] = count
    return count


def invalidate_product_count(tenant_id: int | None = None) -> None:
    with _product_count_lock:
        if tenant_id is None:
            _product_count_cache.clear()
        else:
            _product_count_cache.pop(tenant_id, None)
def _like_pattern(term: str) -> str:
    """Build a SQL LIKE pattern, escaping wildcard characters in the user term."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_products(
    db: Session,
    tenant_id: int,
    query: str,
    limit: int | None = None,
) -> list[Product]:
    """جست‌وجوی محصولات فعال و غیرحذف‌شده در نام و توضیحات با LIKE (BR-…).

    الگوی LIKE «%<term>%» به نام و توضیحات هر دو اعمال می‌شود و کاراکترهای
    نویز LIKE (٪ و _) در کمپین کاربر escape می‌شوند تا نتیجه غیرمنتظره نباشد.
    """
    term = (query or "").strip()
    if not term:
        return []
    pattern = _like_pattern(term)
    stmt = (
        select(Product)
        .where(
            Product.tenant_id == tenant_id,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
            or_(
                Product.name.ilike(pattern),
                Product.description.ilike(pattern),
            ),
        )
        .order_by(Product.sort_order, Product.id)
    )
    if limit is not None and limit > 0:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))


def list_all_products(db: Session, tenant_id: int) -> list[Product]:
    return list(
        db.scalars(
            select(Product)
            .where(Product.tenant_id == tenant_id, Product.is_deleted.is_(False))
            .order_by(Product.sort_order, Product.id)
        )
    )


def get_product_by_slug(db: Session, tenant_id: int, slug: str) -> Product | None:
    return db.scalar(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.slug == slug,
            Product.is_active.is_(True),
            Product.is_deleted.is_(False),
        )
    )


def get_product_by_id(db: Session, tenant_id: int, product_id: int, include_deleted: bool = False) -> Product | None:
    stmt = select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    if not include_deleted:
        stmt = stmt.where(Product.is_deleted.is_(False))
    return db.scalar(stmt)


def _unique_slug(db: Session, tenant_id: int, base: str) -> str:
    slug = base or "product"
    candidate = slug
    i = 2
    while db.scalar(
        select(Product.id).where(Product.tenant_id == tenant_id, Product.slug == candidate)
    ):
        candidate = f"{slug}-{i}"
        i += 1
    return candidate


def _unique_sku(db: Session, tenant_id: int) -> str:
    n = int(db.scalar(select(func.count(Product.id)).where(Product.tenant_id == tenant_id)) or 0) + 1
    while True:
        candidate = f"AH-{n:04d}"
        if not db.scalar(
            select(Product.id).where(Product.tenant_id == tenant_id, Product.sku == candidate)
        ):
            return candidate
        n += 1


def create_product(
    db: Session,
    *,
    name: str,
    price_toman: int,
    unit_label: str,
    description: str = "",
    image_url: str | None = None,
    stock_quantity: int = 0,
    tenant: Tenant | None = None,
    tenant_id: int | None = None,
    sku: str | None = None,
    slug: str | None = None,
    category_name: str | None = None,
    sort_order: int | None = None,
    is_active: bool = True,
    admin_bale_id: str | None = None,
) -> Product:
    """محصول جدید همیشه به تنانت پیش‌فرض وصل می‌شود (tenant_id از تنانت پیش‌فرض)."""
    if tenant is None:
        if tenant_id is not None:
            tenant = db.get(Tenant, tenant_id)
            if tenant is None:
                raise ValueError("تنانت یافت نشد")
        else:
            tenant = get_default_tenant(db)

    if not name or not name.strip():
        raise ValueError("نام محصول الزامی است")
    if not isinstance(price_toman, int) or price_toman <= 0:
        raise ValueError("قیمت باید عدد صحیح مثبت (تومان) باشد")
    if not isinstance(stock_quantity, int) or stock_quantity < 0:
        raise ValueError("موجودی باید عدد صحیح صفر یا بیشتر باشد")

    final_slug = _unique_slug(db, tenant.id, slugify(slug or name))
    final_sku = sku.strip() if sku and sku.strip() else _unique_sku(db, tenant.id)
    if db.scalar(
        select(Product.id).where(Product.tenant_id == tenant.id, Product.sku == final_sku)
    ):
        raise ValueError("کد محصول (SKU) تکراری است")

    if sort_order is None:
        count = int(
            db.scalar(select(func.count(Product.id)).where(Product.tenant_id == tenant.id)) or 0
        )
        sort_order = count + 1

    product = Product(
        tenant_id=tenant.id,
        sku=final_sku,
        name=name.strip(),
        slug=final_slug,
        description=description or "",
        unit_label=(unit_label or "").strip(),
        price_toman=price_toman,
        image_url=image_url or None,
        stock_quantity=stock_quantity,
        category_name=category_name,
        is_active=is_active,
        is_deleted=False,
        sort_order=sort_order,
    )
    db.add(product)
    db.flush()
    _audit(db, tenant.id, admin_bale_id, "product.create", "product", str(product.id),
           {"name": product.name, "price_toman": price_toman, "stock_quantity": stock_quantity})
    db.commit()
    db.refresh(product)
    return product


def update_price(db: Session, product: Product, new_price_toman: int, admin_bale_id: str | None = None) -> Product:
    if not isinstance(new_price_toman, int) or new_price_toman <= 0:
        raise ValueError("قیمت باید عدد صحیح مثبت (تومان) باشد")
    old = product.price_toman
    product.price_toman = new_price_toman
    _audit(db, product.tenant_id, admin_bale_id, "product.update_price", "product", str(product.id),
           {"old": old, "new": new_price_toman})
    db.commit()
    db.refresh(product)
    return product


def update_stock(db: Session, product: Product, new_stock: int, admin_bale_id: str | None = None) -> Product:
    if not isinstance(new_stock, int) or new_stock < 0:
        raise ValueError("موجودی باید عدد صحیح صفر یا بیشتر باشد")
    old = product.stock_quantity
    product.stock_quantity = new_stock
    _audit(db, product.tenant_id, admin_bale_id, "product.update_stock", "product", str(product.id),
           {"old": old, "new": new_stock})
    db.commit()
    db.refresh(product)
    return product


def update_description(db: Session, product: Product, description: str, admin_bale_id: str | None = None) -> Product:
    product.description = description
    _audit(db, product.tenant_id, admin_bale_id, "product.update_description", "product", str(product.id), {})
    db.commit()
    db.refresh(product)
    return product


def update_image(db: Session, product: Product, image_url: str | None, admin_bale_id: str | None = None) -> Product:
    product.image_url = image_url or None
    _audit(db, product.tenant_id, admin_bale_id, "product.update_image", "product", str(product.id), {})
    db.commit()
    db.refresh(product)
    return product


def update_product(
    db: Session,
    product: Product,
    *,
    name: str | None = None,
    price_toman: int | None = None,
    slug: str | None = None,
    description: str | None = None,
    unit_label: str | None = None,
    image_url: str | None = None,
    stock_quantity: int | None = None,
    category_name: str | None = None,
    is_active: bool | None = None,
    sort_order: int | None = None,
    admin_bale_id: str | None = None,
) -> Product:
    """به‌روزرسانی جزئی محصول؛ فیلدهای None دست‌نخورده می‌مانند."""
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError("نام محصول باید متن غیرخالی باشد")
    if price_toman is not None and (not isinstance(price_toman, int) or price_toman <= 0):
        raise ValueError("قیمت باید عدد صحیح مثبت (تومان) باشد")
    if stock_quantity is not None and (not isinstance(stock_quantity, int) or stock_quantity < 0):
        raise ValueError("موجودی باید عدد صحیح صفر یا بیشتر باشد")

    changes: dict = {}
    if name is not None:
        changes["name"] = name.strip()
        product.name = name.strip()
    if price_toman is not None:
        changes["price_toman"] = price_toman
        product.price_toman = price_toman
    if slug is not None:
        changes["slug"] = slug
        product.slug = slug
    if description is not None:
        changes["description"] = description
        product.description = description
    if unit_label is not None:
        changes["unit_label"] = unit_label.strip()
        product.unit_label = unit_label.strip()
    if image_url is not None:
        changes["image_url"] = image_url or None
        product.image_url = image_url or None
    if stock_quantity is not None:
        changes["stock_quantity"] = stock_quantity
        product.stock_quantity = stock_quantity
    if category_name is not None:
        changes["category_name"] = category_name
        product.category_name = category_name
    if is_active is not None:
        changes["is_active"] = is_active
        product.is_active = is_active
    if sort_order is not None:
        changes["sort_order"] = sort_order
        product.sort_order = sort_order

    if changes:
        _audit(db, product.tenant_id, admin_bale_id, "product.update", "product", str(product.id), changes)
        db.commit()
        db.refresh(product)
    return product


def set_active(db: Session, product: Product, active: bool, admin_bale_id: str | None = None) -> Product:
    product.is_active = active
    _audit(db, product.tenant_id, admin_bale_id, "product.set_active", "product", str(product.id), {"is_active": active})
    db.commit()
    db.refresh(product)
    return product


def soft_delete(db: Session, product: Product, admin_bale_id: str | None = None) -> Product:
    """حذف منطقی (BR-07): رکورد و سوابق سفارش حفظ می‌شود، فقط نمایش/خرید قطع است."""
    product.is_deleted = True
    product.is_active = False
    _audit(db, product.tenant_id, admin_bale_id, "product.delete", "product", str(product.id), {})
    db.commit()
    db.refresh(product)
    return product
