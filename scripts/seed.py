"""ساخت جداول + تنانت پیش‌فرض + محصولات نمونه (قابل اجرا به‌صورت دستی).

    python scripts/seed.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal, init_db  # noqa: E402
from app.services.seed_service import seed_sample_products  # noqa: E402
from app.services.tenant_service import seed_default_tenant  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # کنسول ویندوز
    except Exception:
        pass
    init_db()
    db = SessionLocal()
    try:
        tenant = seed_default_tenant(db)
        created = seed_sample_products(db, tenant)
        print(f"تنانت پیش‌فرض: id={tenant.id} slug={tenant.slug}")
        print(f"محصول نمونه ایجادشده در این اجرا: {created}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
