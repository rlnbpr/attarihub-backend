from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import decode_customer_token
from app.db.session import get_db
from app.models import Customer, Tenant
from app.services.tenant_service import get_default_tenant


def get_tenant(db: Session = Depends(get_db)) -> Tenant:
    return get_default_tenant(db)


def get_current_customer(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
) -> Customer:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="برای این عملیات باید وارد حساب شوید",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_customer_token(token, expected_type="access")
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="نشست نامعتبر یا منقضی است")
    try:
        customer_id = int(payload.get("sub") or "")
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="نشست نامعتبر است") from None
    customer = db.get(Customer, customer_id)
    if customer is None or customer.tenant_id != tenant.id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="حساب کاربری یافت نشد")
    return customer


def value_error_to_http(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))
