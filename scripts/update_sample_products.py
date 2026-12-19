"""به‌روزرسانی توضیحات/تصاویر ۷ محصول نمونه روی دیتابیس موجود (قابل اجرا مکرر).

    python scripts/update_sample_products.py

seed فقط وقتی تنانت محصولی ندارد اجرا می‌شود؛ این اسکریپت برای دیتابیس‌هایی است
که قبلاً seed شده‌اند. قیمت، موجودی، نام و واحد فروش دست‌کاری نمی‌شوند.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal, init_db  # noqa: E402
from app.models import Product  # noqa: E402
from app.services import catalog_service  # noqa: E402
from app.services.seed_service import SAMPLE_PRODUCTS  # noqa: E402
from app.services.tenant_service import seed_default_tenant  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    init_db()
    db = SessionLocal()
    updated = created = missing_slug_blocked = 0
    try:
        tenant = seed_default_tenant(db)
        for idx, item in enumerate(SAMPLE_PRODUCTS, start=1):
            product = db.scalar(
                select(Product).where(
                    Product.tenant_id == tenant.id, Product.name == item["name"]
                )
            ) or db.scalar(
                select(Product).where(
                    Product.tenant_id == tenant.id, Product.slug == item["slug"]
                )
            )
            if product is None:
                catalog_service.create_product(
                    db,
                    tenant=tenant,
                    name=item["name"],
                    slug=item["slug"],
                    unit_label=item["unit_label"],
                    price_toman=item["price_toman"],
                    description=item["description"],
                    image_url=item["image_url"],
                    category_name=item["category_name"],
                    stock_quantity=item["stock_quantity"],
                    sort_order=idx,
                )
                created += 1
                print(f"ایجاد شد: {item['name']} ({item['slug']})")
                continue

            # اسلاگ یونیکد (فارسی) — فقط اگر اسلاگ دیگری با همان مقدار وجود ندارد.
            conflict = db.scalar(
                select(Product.id).where(
                    Product.tenant_id == tenant.id,
                    Product.slug == item["slug"],
                    Product.id != product.id,
                )
            )
            if conflict:
                missing_slug_blocked += 1
                print(f"هشدار: اسلاگ {item['slug']} قبلاً استفاده شده؛ اسلاگ «{product.name}» تغییر نکرد.")
            else:
                product.slug = item["slug"]
            product.category_name = item["category_name"]
            product.sort_order = idx
            db.commit()

            catalog_service.update_description(db, product, item["description"])
            catalog_service.update_image(db, product, item["image_url"])
            updated += 1
            print(f"به‌روزرسانی شد: {product.name} -> slug={product.slug} image={product.image_url}")
    finally:
        db.close()
    print(f"خلاصه: به‌روزرسانی={updated} ایجاد={created} تداخل اسلاگ={missing_slug_blocked}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
