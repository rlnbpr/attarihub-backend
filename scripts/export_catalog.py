"""خروجی CSV/JSON کاتالوگ ۷ محصول نمونه از دیتابیس.

    python scripts/export_catalog.py

خروجی: docs/product-catalog-7.json و docs/product-catalog-7.csv
فیلدهای ناموجود خالی می‌مانند (چیزی حدس زده نمی‌شود). قیمت‌ها تومان صحیح‌اند.
"""

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal, init_db  # noqa: E402
from app.services.catalog_service import list_all_products  # noqa: E402
from app.services.tenant_service import get_default_tenant  # noqa: E402

OUT_DIR = Path(__file__).resolve().parents[2] / "docs"

NOTES = {
    "asal-khashkhash": (
        "ابهام نام: «عسل خشخاش» می‌تواند عسل شهد گل خشخاش یا محصول ترکیبی عسل و دانه خشخاش باشد؛ "
        "ترکیب دقیق باید از برچسب/تأمین‌کننده تأیید شود."
    ),
    "rob-sib": "وجود شکر/عسل افزوده به تولیدکننده بستگی دارد؛ روی برچسب بررسی شود.",
    "rob-beh": "وجود شکر/عسل افزوده به تولیدکننده بستگی دارد؛ روی برچسب بررسی شود.",
}

FIELDS = [
    "product_name", "brand", "manufacturer", "model_number", "sku", "slug",
    "category", "subcategory", "product_description", "technical_specifications",
    "unit_label", "regular_price_toman", "discounted_price_toman", "currency",
    "stock_availability", "stock_quantity_internal", "product_variants",
    "product_page_url", "product_image_url", "source_website",
    "extraction_datetime", "notes",
]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    init_db()
    db = SessionLocal()
    try:
        tenant = get_default_tenant(db)
        products = list_all_products(db, tenant.id)
    finally:
        db.close()

    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for p in products:
        rows.append(
            {
                "product_name": p.name,
                "brand": "",
                "manufacturer": "",
                "model_number": "",
                "sku": p.sku,
                "slug": p.slug,
                "category": p.category_name or "",
                "subcategory": "",
                "product_description": p.description,
                "technical_specifications": f"واحد فروش: {p.unit_label}",
                "unit_label": p.unit_label,
                "regular_price_toman": p.price_toman,
                "discounted_price_toman": "",
                "currency": "TOMAN",
                "stock_availability": "موجود" if p.is_available else "ناموجود",
                "stock_quantity_internal": p.stock_quantity,
                "product_variants": "",
                "product_page_url": f"/products/{p.slug}",
                "product_image_url": p.image_url or "",
                "source_website": "AttariHub (کاتالوگ داخلی)",
                "extraction_datetime": now,
                "notes": NOTES.get(p.slug, ""),
            }
        )

    summary = {
        "products_discovered": len(rows),
        "products_extracted": sum(1 for r in rows if r["product_description"]),
        "products_with_image": sum(1 for r in rows if r["product_image_url"]),
        "products_with_missing_price": sum(1 for r in rows if not r["regular_price_toman"]),
        "duplicate_candidates": 0,
        "categories": sorted({r["category"] for r in rows if r["category"]}),
        "extraction_errors": [],
        "ambiguous_products": [slug for slug in NOTES],
        "generated_at": now,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "product-catalog-7.json"
    csv_path = OUT_DIR / "product-catalog-7.csv"
    json_path.write_text(
        json.dumps({"summary": summary, "products": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with csv_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"JSON: {json_path}")
    print(f"CSV : {csv_path}")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
