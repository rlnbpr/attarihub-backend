"""تعیین نقش ادمین برای یک مشتری (فقط برای راه‌اندازی/تصحیح). استفاده:

    python -c "exec(open(r'<path>/scripts/set_admin.py').read())"

یا کپی کنید به scripts/ و با ایمیل اجرا کنید. پیش‌فرض رمز: P@ss123
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal  # noqa: E402
from app.models import Customer  # noqa: E402


def set_admin(email: str) -> bool:
    with SessionLocal() as db:
        customer = db.query(Customer).filter(Customer.email == email).one_or_none()
        if customer is None:
            print(f"کارتری با ایمیل {email} یافت نشد")
            return False
        customer.is_admin = True
        db.commit()
        print(f"is_admin=True برای {customer.id} ({email})")
        return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("استفاده: python scripts/set_admin.py <email>")
        sys.exit(1)
    set_admin(sys.argv[1])
