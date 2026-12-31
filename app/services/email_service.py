import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmailNotConfigured(RuntimeError):
    pass


def send_email(
    to: str,
    subject: str,
    text: str | None = None,
    html: str | None = None,
) -> None:
    """ارسال ایمیل عمومی با Resend API. کلید فقط سمت سرور می‌ماند."""
    settings = get_settings()
    if not settings.resend_api_key:
        raise EmailNotConfigured("RESEND_API_KEY تنظیم نشده است")

    if text is None and html is None:
        raise ValueError("حداقل یکی از text یا html باید ارسال شود")

    payload = {
        "from": settings.resend_from_email,
        "to": [to],
        "subject": subject,
    }
    if text is not None:
        payload["text"] = text
    if html is not None:
        payload["html"] = html

    headers = {
        "Authorization": f"Bearer {settings.resend_api_key}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=15.0) as client:
        resp = client.post("https://api.resend.com/emails", json=payload, headers=headers)
    if resp.status_code >= 400:
        logger.warning("Resend send failed status=%s body=%s", resp.status_code, resp.text[:500])
        if not settings.is_production:
            raise EmailNotConfigured("ارسال ایمیل ناموفق در محیط توسعه")
        raise RuntimeError("ارسال ایمیل ممکن نشد؛ دوباره تلاش کنید")


def send_login_email(email: str, raw_token: str) -> None:
    """ارسال کد ورود با Resend API. کلید فقط سمت سرور می‌ماند."""
    text = (
        "کد تایید ۶ رقمی شما به AttariHub:\n\n"
        f"{raw_token}\n\n"
        "این کد ۱۵ دقیقه اعتبار دارد و یک‌بار مصرف است.\n"
        "اگر شما درخواست کد نداده‌اید، این ایمیل را نادیده بگیرید.\n"
    )
    send_email(
        to=email.strip().lower(),
        subject="کد ورود به AttariHub",
        text=text,
    )
