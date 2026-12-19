import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import generate_login_token, hash_token, hash_password, verify_password
from app.core.utils import normalize_email, normalize_phone
from app.db.base import utcnow
from app.models import Customer, EmailLoginToken, Tenant

logger = logging.getLogger(__name__)

LOGIN_TOKEN_TTL_MINUTES = 15
REGISTER_TOKEN_TTL_MINUTES = 15


def _find_by_email(db: Session, tenant_id: int, email: str) -> Customer | None:
    return db.scalar(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.email == email)
    )


def _find_by_phone(db: Session, tenant_id: int, phone: str) -> Customer | None:
    return db.scalar(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == phone)
    )


def _find_by_bale_id(db: Session, tenant_id: int, bale_user_id: str) -> Customer | None:
    return db.scalar(
        select(Customer).where(
            Customer.tenant_id == tenant_id, Customer.bale_user_id == str(bale_user_id)
        )
    )


def find_or_create_by_email(db: Session, tenant: Tenant, email: str) -> Customer:
    email_norm = normalize_email(email)
    if not email_norm:
        raise ValueError("ایمیل نامعتبر است")
    customer = _find_by_email(db, tenant.id, email_norm)
    if customer is None:
        customer = Customer(tenant_id=tenant.id, email=email_norm, email_verified=False)
        db.add(customer)
        db.commit()
        db.refresh(customer)
    return customer


def find_or_create_by_phone(db: Session, tenant: Tenant, phone: str) -> Customer:
    phone_norm = normalize_phone(phone)
    if not phone_norm:
        raise ValueError("شماره موبایل نامعتبر است")
    customer = _find_by_phone(db, tenant.id, phone_norm)
    if customer is None:
        customer = Customer(tenant_id=tenant.id, phone=phone_norm, phone_verified=False)
        db.add(customer)
        db.commit()
        db.refresh(customer)
    return customer


def request_email_login(db: Session, tenant: Tenant, email: str) -> tuple[Customer, str]:
    customer = find_or_create_by_email(db, tenant, email)
    raw_token = generate_login_token()
    row = EmailLoginToken(
        tenant_id=tenant.id,
        customer_id=customer.id,
        email=customer.email or "",
        token_hash=hash_token(raw_token),
        purpose="login",
        expires_at=utcnow() + timedelta(minutes=LOGIN_TOKEN_TTL_MINUTES),
    )
    db.add(row)
    db.commit()
    return customer, raw_token


def request_email_registration(db: Session, tenant: Tenant, email: str) -> tuple[Customer, str]:
    """درخواست ثبت‌نام: ارسال OTP به ایمیل برای تأیید ایمیل قبل از ثبت‌نام."""
    email_norm = normalize_email(email)
    if not email_norm:
        raise ValueError("ایمیل نامعتبر است")
    
    # بررسی وجود ایمیل قبلی
    existing = _find_by_email(db, tenant.id, email_norm)
    if existing is not None:
        if existing.password_hash is not None:
            raise ValueError("این ایمیل قبلاً ثبت‌نام کرده است. لطفاً وارد شوید.")
        # اگر کاربر وجود دارد اما رمز ندارد، می‌توانیم OTP جدید بفرستیم
    
    customer = find_or_create_by_email(db, tenant, email_norm)
    raw_token = generate_login_token()
    row = EmailLoginToken(
        tenant_id=tenant.id,
        customer_id=customer.id,
        email=customer.email or "",
        token_hash=hash_token(raw_token),
        purpose="register",
        expires_at=utcnow() + timedelta(minutes=REGISTER_TOKEN_TTL_MINUTES),
    )
    db.add(row)
    db.commit()
    return customer, raw_token


def verify_email_login(db: Session, tenant: Tenant, email: str, raw_token: str) -> Customer:
    email_norm = normalize_email(email)
    if not email_norm or not raw_token:
        raise ValueError("ایمیل یا کد ورود نامعتبر است")
    row = db.scalar(
        select(EmailLoginToken)
        .where(
            EmailLoginToken.tenant_id == tenant.id,
            EmailLoginToken.email == email_norm,
            EmailLoginToken.token_hash == hash_token(raw_token.strip()),
            EmailLoginToken.used_at.is_(None),
            EmailLoginToken.purpose == "login",
        )
        .order_by(EmailLoginToken.id.desc())
    )
    if row is None:
        raise ValueError("کد ورود نامعتبر است")
    expires_at = row.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone as _tz
        expires_at = expires_at.replace(tzinfo=_tz.utc)
    if expires_at < utcnow():
        raise ValueError("کد ورود منقضی شده است؛ دوباره درخواست ورود دهید")
    customer = db.get(Customer, row.customer_id) if row.customer_id else None
    if customer is None:
        customer = find_or_create_by_email(db, tenant, email_norm)
    row.used_at = utcnow()
    customer.email_verified = True
    db.commit()
    db.refresh(customer)
    return customer


def complete_registration(db: Session, tenant: Tenant, email: str, raw_token: str, password: str) -> Customer:
    """تکمیل ثبت‌نام: تأیید OTP و تنظیم رمز عبور."""
    email_norm = normalize_email(email)
    if not email_norm or not raw_token or not password:
        raise ValueError("ایمیل، کد یا رمز عبور نامعتبر است")
    
    row = db.scalar(
        select(EmailLoginToken)
        .where(
            EmailLoginToken.tenant_id == tenant.id,
            EmailLoginToken.email == email_norm,
            EmailLoginToken.token_hash == hash_token(raw_token.strip()),
            EmailLoginToken.used_at.is_(None),
            EmailLoginToken.purpose == "register",
        )
        .order_by(EmailLoginToken.id.desc())
    )
    if row is None:
        raise ValueError("کد تأیید نامعتبر یا منقضی شده است")
    
    expires_at = row.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone as _tz
        expires_at = expires_at.replace(tzinfo=_tz.utc)
    if expires_at < utcnow():
        raise ValueError("کد تأیید منقضی شده است؛ دوباره درخواست ثبت‌نام دهید")
    
    customer = db.get(Customer, row.customer_id) if row.customer_id else None
    if customer is None:
        customer = find_or_create_by_email(db, tenant, email_norm)
    
    # بررسی اینکه قبلاً رمز نداشته باشد
    if customer.password_hash is not None:
        raise ValueError("این حساب قبلاً ثبت‌نام کامل داشته است. لطفاً وارد شوید.")
    
    customer.password_hash = hash_password(password)
    customer.email_verified = True
    row.used_at = utcnow()
    db.commit()
    db.refresh(customer)
    return customer


def login_by_email_password(db: Session, tenant: Tenant, email: str, password: str) -> Customer:
    """ورود با ایمیل و رمز عبور."""
    email_norm = normalize_email(email)
    if not email_norm or not password:
        raise ValueError("ایمیل یا رمز عبور نامعتبر است")
    
    customer = _find_by_email(db, tenant.id, email_norm)
    if customer is None:
        raise ValueError("ایمیل یا رمز عبور نادرست است")
    
    if customer.password_hash is None:
        raise ValueError("این حساب رمز عبور ندارد. لطفاً از طریق ایمیل ثبت‌نام کنید.")
    
    if not verify_password(password, customer.password_hash):
        raise ValueError("ایمیل یا رمز عبور نادرست است")
    
    if not customer.email_verified:
        raise ValueError("ایمیل شما هنوز تأیید نشده است. لطفاً ابتدا ایمیل را تأیید کنید.")
    
    logger.info("email/password login customer_id=%s", customer.id)
    return customer


def login_by_phone(db: Session, tenant: Tenant, phone: str) -> Customer:
    """ورود با موبایل بدون OTP در فاز ۱ (BR-16/OQ-02) — phone_verified=False می‌ماند."""
    customer = find_or_create_by_phone(db, tenant, phone)
    logger.info("phone login (no OTP phase-1) customer_id=%s", customer.id)
    return customer


def get_customer_by_bale_id(db: Session, tenant_id: int, bale_user_id: str | int) -> Customer | None:
    return _find_by_bale_id(db, tenant_id, str(bale_user_id))


def link_bale_customer(
    db: Session,
    tenant: Tenant,
    *,
    bale_user_id: str | int,
    identifier: str,
    bale_username: str | None = None,
    display_name: str | None = None,
) -> Customer:
    """اتصال حساب بات به حساب وب با همان ایمیل/موبایل (D-12/US-04b).

    اگر حساب منطبق نباشد مشتری جدید با همان شناسه ساخته می‌شود تا خرید متوقف نشود.
    """
    bale_id = str(bale_user_id)
    ident = (identifier or "").strip()
    email_norm = normalize_email(ident)
    phone_norm = normalize_phone(ident) if not email_norm else None
    if not email_norm and not phone_norm:
        raise ValueError("موبایل یا ایمیل نامعتبر است؛ مثال: 09123456789 یا شما@مثال.com")

    by_identifier = (
        _find_by_email(db, tenant.id, email_norm)
        if email_norm
        else _find_by_phone(db, tenant.id, phone_norm or "")
    )
    by_bale = _find_by_bale_id(db, tenant.id, bale_id)

    if by_identifier is not None and by_bale is not None and by_identifier.id != by_bale.id:
        # این bale قبلاً به حساب دیگری وصل بوده؛ اتصال جدید جایگزین می‌شود (فاز ۱)
        by_bale.bale_user_id = None
        by_bale = None

    customer = by_identifier or by_bale
    if customer is None:
        customer = Customer(
            tenant_id=tenant.id,
            email=email_norm,
            phone=phone_norm,
            display_name=display_name,
        )
        db.add(customer)
        db.flush()
    else:
        if email_norm and not customer.email:
            customer.email = email_norm
        if phone_norm and not customer.phone:
            customer.phone = phone_norm

    customer.bale_user_id = bale_id
    if bale_username:
        customer.bale_username = bale_username
    if display_name and not customer.display_name:
        customer.display_name = display_name
    db.commit()
    db.refresh(customer)
    return customer
