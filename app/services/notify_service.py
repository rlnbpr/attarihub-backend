"""اعلان‌های بات: تلاش best-effort است؛ نبود توکن/خطای بله جریان اصلی را نمی‌شکند."""

import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Customer
from app.services.bale_client import BaleClient, BaleApiError

logger = logging.getLogger(__name__)


def get_bale_client() -> BaleClient:
    return BaleClient(get_settings().bale_token_value)


def notify_admins(text: str, client: BaleClient | None = None) -> bool:
    settings = get_settings()
    client = client or get_bale_client()
    if not getattr(client, "configured", True) or not settings.admin_bale_id_set:
        return False
    sent = False
    for admin_id in sorted(settings.admin_bale_id_set):
        try:
            client.send_message(admin_id, text)
            sent = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify admin %s failed: %s", admin_id, exc)
    return sent


def notify_customer(db: Session, customer: Customer | None, text: str,
                    client: BaleClient | None = None) -> bool:
    if customer is None or not customer.bale_user_id:
        return False
    client = client or get_bale_client()
    if not getattr(client, "configured", True):
        return False
    try:
        client.send_message(customer.bale_user_id, text)
        return True
    except (BaleApiError, Exception) as exc:  # noqa: BLE001
        logger.warning("notify customer failed: %s", exc)
        return False
