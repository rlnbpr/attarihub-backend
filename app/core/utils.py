import re
import unicodedata
import uuid

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_english_digits(value: str) -> str:
    return str(value).translate(_FA_DIGITS)


def parse_int_fa(value: object) -> int | None:
    """تبدیل ورودی کاربر (فارسی/با جداکننده هزارگان) به int؛ None اگر نامعتبر."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    s = to_english_digits(str(value)).strip()
    s = s.replace(",", "").replace("٬", "").replace(" ", "").replace("_", "")
    if not re.fullmatch(r"-?\d+", s or ""):
        return None
    try:
        return int(s)
    except ValueError:
        return None


def normalize_phone(raw: object) -> str | None:
    """نرمال‌سازی موبایل ایرانی به 09xxxxxxxxx؛ None اگر نامعتبر."""
    if raw is None:
        return None
    s = to_english_digits(str(raw)).strip()
    s = re.sub(r"[\s\-()]", "", s)
    if s.startswith("+98"):
        s = "0" + s[3:]
    elif s.startswith("0098"):
        s = "0" + s[4:]
    elif s.startswith("98") and len(s) == 12:
        s = "0" + s[2:]
    if re.fullmatch(r"09\d{9}", s):
        return s
    return None


def normalize_email(raw: object) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s):
        return s
    return None


def slugify(text: str) -> str:
    """اسلاگ ASCII از نام محصول؛ برای نام فارسی fallback یکتا تولید می‌کند."""
    s = to_english_digits(text or "").lower().strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)[:60].strip("-")
    if s:
        return s
    return f"product-{uuid.uuid4().hex[:8]}"


def format_toman(amount: int) -> str:
    return f"{int(amount):,} تومان".replace(",", "٬")


def mask_identifier(identifier: str) -> str:
    if "@" in identifier:
        local, domain = identifier.split("@", 1)
        return (local[:2] + "***@" + domain) if len(local) > 2 else "***@" + domain
    if len(identifier) >= 7:
        return identifier[:4] + "***" + identifier[-2:]
    return "***"
