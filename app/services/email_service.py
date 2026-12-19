import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmailNotConfigured(RuntimeError):
    pass


def send_login_email(email: str, raw_token: str) -> None:
    """ارسال کد ورود با Resend API. کلید فقط سمت سرور می‌ماند."""
    settings = get_settings()
    if not settings.resend_api_key:
        raise EmailNotConfigured("RESEND_API_KEY تنظیم نشده است")

    text = (
        "کد تایید ۶ رقمی شما به AttariHub:\n\n"
        f"{raw_token}\n\n"
        "این کد ۱۵ دقیقه اعتبار دارد و یک‌بار مصرف است.\n"
        "اگر شما درخواست کد نداده‌اید، این ایمیل را نادیده بگیرید.\n"
    )
    payload = {
        "from": settings.resend_from_email,
        "to": [email],
        "subject": "کد ورود به AttariHub",
        "text": text,
    }
    headers = {
        "Authorization": f"Bearer {settings.resend_api_key}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=15.0) as client:
        resp = client.post("https://api.resend.com/emails", json=payload, headers=headers)
    if resp.status_code >= 400:
        logger.warning("Resend send failed status=%s body=%s", resp.status_code, resp.text[:500])
        # در حالت توسعه، اگر ارسال ناموفق بود، اجازه بدهیم توکن در پاسخ برگردد
        if not settings.is_production:
            raise EmailNotConfigured("ارسال ایمیل ناموفق در محیط توسعه")
        raise RuntimeError("ارسال ایمیل ممکن نشد؛ دوباره تلاش کنید")
