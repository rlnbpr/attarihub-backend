import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_tenant
from app.core.config import get_settings
from app.core.security import create_customer_token, decode_customer_token
from app.db.session import get_db
from app.models import Customer, Tenant
from app.schemas.auth import (
    CustomerOut,
    EmailRequestIn,
    EmailRequestOut,
    EmailSendIn,
    EmailVerifyIn,
    LoginIn,
    PhoneLoginIn,
    RefreshIn,
    RegisterCompleteIn,
    TokenPairOut,
)
from app.services import auth_service
from app.services.email_service import EmailNotConfigured, send_email, send_login_email
from app.services.notify_service import notify_admins

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def _customer_out(customer: Customer) -> CustomerOut:
    return CustomerOut(
        id=customer.id,
        email=customer.email,
        email_verified=customer.email_verified,
        phone=customer.phone,
        phone_verified=customer.phone_verified,
        display_name=customer.display_name,
        bale_linked=bool(customer.bale_user_id),
        is_admin=customer.is_admin,
    )


def _issue_tokens(customer: Customer, tenant: Tenant) -> TokenPairOut:
    return TokenPairOut(
        access_token=create_customer_token(customer.id, tenant.slug, "access"),
        refresh_token=create_customer_token(customer.id, tenant.slug, "refresh"),
    )


@router.post("/email/request", response_model=EmailRequestOut)
def request_email(payload: EmailRequestIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """درخواست کد ورود برای کاربر موجود."""
    try:
        _customer, raw_token = auth_service.request_email_login(db, tenant, payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    settings = get_settings()
    try:
        send_login_email(payload.email.strip().lower(), raw_token)
    except EmailNotConfigured:
        if settings.auth_dev_expose_token and not settings.is_production:
            logger.warning("Resend تنظیم نشده؛ توکن فقط برای توسعه برگردانده شد")
            return EmailRequestOut(message="کد ورود ساخته شد (حالت توسعه، Resend تنظیم نشده)", dev_token=raw_token)
        raise HTTPException(status_code=503, detail="ارسال ایمیل پیکربندی نشده است") from None
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return EmailRequestOut()


@router.post("/email/verify", response_model=TokenPairOut)
def verify_email(payload: EmailVerifyIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """تأیید کد ورود و صدور توکن برای کاربر موجود."""
    try:
        customer = auth_service.verify_email_login(db, tenant, payload.email, payload.token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _issue_tokens(customer, tenant)


@router.post("/register/request", response_model=EmailRequestOut)
def request_registration(payload: EmailRequestIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """درخواست ثبت‌نام جدید: ارسال کد OTP به ایمیل."""
    try:
        _customer, raw_token = auth_service.request_email_registration(db, tenant, payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    settings = get_settings()
    try:
        send_login_email(payload.email.strip().lower(), raw_token)
    except EmailNotConfigured:
        if settings.auth_dev_expose_token and not settings.is_production:
            logger.warning("Resend تنظیم نشده؛ توکن فقط برای توسعه برگردانده شد")
            return EmailRequestOut(message="کد ثبت‌نام ساخته شد (حالت توسعه، Resend تنظیم نشده)", dev_token=raw_token)
        raise HTTPException(status_code=503, detail="ارسال ایمیل پیکربندی نشده است") from None
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return EmailRequestOut()


@router.post("/register/complete", response_model=TokenPairOut)
def complete_registration(payload: RegisterCompleteIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """تکمیل ثبت‌نام: تأیید OTP و تنظیم رمز عبور."""
    try:
        customer = auth_service.complete_registration(db, tenant, payload.email, payload.token, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    notify_admins(
        f"مشتری جدید در وب ثبت‌نام کرد\n"
        f"ایمیل: {customer.email}\n"
        f"شناسه مشتری: {customer.id}"
    )
    return _issue_tokens(customer, tenant)


@router.post("/login", response_model=TokenPairOut)
def login_password(payload: LoginIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """ورود با ایمیل و رمز عبور."""
    try:
        customer = auth_service.login_by_email_password(db, tenant, payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _issue_tokens(customer, tenant)


@router.post("/phone", response_model=TokenPairOut)
def login_phone(payload: PhoneLoginIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """ورود با موبایل بدون OTP در فاز ۱ (D-11/BR-16) — phone_verified=False می‌ماند."""
    try:
        customer = auth_service.login_by_phone(db, tenant, payload.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _issue_tokens(customer, tenant)


@router.post("/refresh", response_model=TokenPairOut)
def refresh(payload: RefreshIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    decoded = decode_customer_token(payload.refresh_token, expected_type="refresh")
    if decoded is None:
        raise HTTPException(status_code=401, detail="توکن تازه‌سازی نامعتبر یا منقضی است")
    try:
        customer_id = int(decoded.get("sub") or "")
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="توکن نامعتبر است") from None
    customer = db.get(Customer, customer_id)
    if customer is None or customer.tenant_id != tenant.id:
        raise HTTPException(status_code=401, detail="حساب کاربری یافت نشد")
    return _issue_tokens(customer, tenant)


@router.get("/me", response_model=CustomerOut)
def me(customer: Customer = Depends(get_current_customer)):
    return _customer_out(customer)


@router.post("/logout")
def logout():
    return {"message": "از حساب خارج شدید؛ توکن را در کلاینت حذف کنید"}


@router.post("/email/send", response_model=dict)
def send_email_api(
    payload: EmailSendIn,
    customer: Customer = Depends(get_current_customer),
):
    """ارسال ایمیل دلخواه (فقط کاربران وارد شده؛ کلید Resend سمت سرور می‌ماند)."""
    try:
        send_email(
            to=payload.to,
            subject=payload.subject,
            text=payload.text,
            html=payload.html,
        )
    except EmailNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"message": "ایمیل با موفقیت ارسال شد"}
