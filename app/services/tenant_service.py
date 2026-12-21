import logging
import threading
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ShopSetting, Tenant

logger = logging.getLogger(__name__)

_settings_cache: dict[int, dict] = {}
_settings_cache_lock = threading.Lock()


def get_default_tenant(db: Session) -> Tenant:
    """تنانت پیش‌فرض فاز ۱ (DEFAULT_TENANT_SLUG). اگر نباشد ساخته می‌شود."""
    settings = get_settings()
    tenant = db.scalar(select(Tenant).where(Tenant.slug == settings.default_tenant_slug))
    if tenant is None:
        tenant = Tenant(
            name=settings.default_tenant_name,
            slug=settings.default_tenant_slug,
            status="active",
            timezone="Asia/Tehran",
            currency="TOMAN",
            language="fa",
        )
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
        ensure_default_settings(db, tenant)
    return tenant


def get_setting(db: Session, tenant_id: int, key: str, default: str = "") -> str:
    row = db.scalar(
        select(ShopSetting).where(ShopSetting.tenant_id == tenant_id, ShopSetting.key == key)
    )
    return row.value if row is not None else default


def set_setting(db: Session, tenant_id: int, key: str, value: str, commit: bool = True) -> None:
    row = db.scalar(
        select(ShopSetting).where(ShopSetting.tenant_id == tenant_id, ShopSetting.key == key)
    )
    if row is None:
        db.add(ShopSetting(tenant_id=tenant_id, key=key, value=value))
    else:
        row.value = value
    if commit:
        db.commit()
    # کش را برای این تنانت معتبر نیست می‌کند تا خواندن بعدی از دیتابیس بگیرد
    with _settings_cache_lock:
        _settings_cache.pop(tenant_id, None)


def ensure_default_settings(db: Session, tenant: Tenant) -> None:
    settings = get_settings()
    defaults = {
        "shipping.method": "postal",
        "shipping.flat_fee_toman": str(settings.default_shipping_fee_toman),
        "card_to_card.number": settings.card_to_card_number,
        "card_to_card.owner_name": settings.card_to_card_owner_name,
        "support_contact": settings.support_contact,
        "bale_bot.link": settings.bale_bot_url,
    }
    for key, value in defaults.items():
        row = db.scalar(
            select(ShopSetting).where(
                ShopSetting.tenant_id == tenant.id, ShopSetting.key == key
            )
        )
        if row is None:
            db.add(ShopSetting(tenant_id=tenant.id, key=key, value=value))
        else:
            # متغیر محیطی سرور برExpression دیتابیس precedence دارد
            row.value = value
    db.commit()
    # کش را معتبر نیست می‌کند تا خواندن بعدی از دیتابیس بگیرد (brook env متغیرها applied شده‌اند)
    with _settings_cache_lock:
        _settings_cache.pop(tenant.id, None)


def seed_default_tenant(db: Session) -> Tenant:
    tenant = get_default_tenant(db)
    ensure_default_settings(db, tenant)
    return tenant


def shop_settings(db: Session, tenant: Tenant) -> dict:
    # اگر در کش وجود دارد، از دیتابیس خواندن را رد می‌کند (تا ریستارت یا تغییر تنظیمات)
    with _settings_cache_lock:
        cached = _settings_cache.get(tenant.id)
    if cached is not None:
        return cached

    try:
        fee = int(get_setting(db, tenant.id, "shipping.flat_fee_toman", "0") or 0)
    except ValueError:
        fee = get_settings().default_shipping_fee_toman
    data = {
        "shipping_method": get_setting(db, tenant.id, "shipping.method", "postal") or "postal",
        "shipping_fee_toman": fee,
        "card_to_card_number": get_setting(db, tenant.id, "card_to_card.number", ""),
        "card_to_card_owner_name": get_setting(db, tenant.id, "card_to_card.owner_name", ""),
        "support_contact": get_setting(db, tenant.id, "support_contact", ""),
        "bale_bot_url": get_setting(db, tenant.id, "bale_bot.link", ""),
    }

    with _settings_cache_lock:
        _settings_cache[tenant.id] = data
    return data
