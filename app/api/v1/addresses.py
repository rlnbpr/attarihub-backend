from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_tenant
from app.db.session import get_db
from app.models import Customer, CustomerAddress, Tenant
from app.schemas.address import CustomerAddressIn, CustomerAddressOut

router = APIRouter(prefix="/addresses", tags=["addresses"])


def _ensure_single_default(db: Session, tenant_id: int, customer_id: int, exclude_id: int | None = None) -> None:
    """اگر آدرس جدید پیش‌فرض تعیین شد، بقیه آدرس‌های مشتری را غیرپیش‌فرض می‌کند."""
    q = db.query(CustomerAddress).filter(
        CustomerAddress.customer_id == customer_id,
        CustomerAddress.tenant_id == tenant_id,
        CustomerAddress.is_default == True,  # noqa: E712
    )
    if exclude_id is not None:
        q = q.filter(CustomerAddress.id != exclude_id)
    q.update({CustomerAddress.is_default: False}, synchronize_session=False)


def _address_out(address: CustomerAddress) -> CustomerAddressOut:
    return CustomerAddressOut(
        id=address.id,
        title=address.title,
        full_name=address.full_name,
        phone=address.phone,
        address=address.address,
        postal_code=address.postal_code,
        is_default=address.is_default,
        created_at=address.created_at.isoformat(),
        updated_at=address.updated_at.isoformat(),
    )


@router.get("", response_model=list[CustomerAddressOut])
def list_addresses(
    customer: Customer = Depends(get_current_customer),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    """لیست همه آدرس‌های مشتری جاری."""
    rows = (
        db.query(CustomerAddress)
        .filter(
            CustomerAddress.customer_id == customer.id,
            CustomerAddress.tenant_id == tenant.id,
        )
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.created_at.desc())
        .all()
    )
    return [_address_out(r) for r in rows]


@router.post("", response_model=CustomerAddressOut, status_code=status.HTTP_201_CREATED)
def create_address(
    payload: CustomerAddressIn,
    customer: Customer = Depends(get_current_customer),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    """ایجاد آدرس جدید برای مشتری جاری."""
    # اگر پیش‌فرض باشد، بقیه را غیرپیش‌فرض کن
    if payload.is_default:
        _ensure_single_default(db, tenant.id, customer.id)

    address = CustomerAddress(
        tenant_id=tenant.id,
        customer_id=customer.id,
        title=payload.title,
        full_name=payload.full_name,
        phone=payload.phone,
        address=payload.address,
        postal_code=payload.postal_code,
        is_default=payload.is_default,
    )
    db.add(address)
    db.commit()
    db.refresh(address)
    return _address_out(address)


@router.put("/{address_id}", response_model=CustomerAddressOut)
def update_address(
    address_id: int,
    payload: CustomerAddressIn,
    customer: Customer = Depends(get_current_customer),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    """به‌روزرسانی یک آدرس موجود (فقط مالک آدرس)."""
    address = (
        db.query(CustomerAddress)
        .filter(
            CustomerAddress.id == address_id,
            CustomerAddress.customer_id == customer.id,
            CustomerAddress.tenant_id == tenant.id,
        )
        .first()
    )
    if address is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="آدرس یافت نشد",
        )

    if payload.is_default:
        _ensure_single_default(db, tenant.id, customer.id, exclude_id=address_id)

    address.title = payload.title
    address.full_name = payload.full_name
    address.phone = payload.phone
    address.address = payload.address
    address.postal_code = payload.postal_code
    address.is_default = payload.is_default
    db.commit()
    db.refresh(address)
    return _address_out(address)


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(
    address_id: int,
    customer: Customer = Depends(get_current_customer),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    """حذف یک آدرس (فقط مالک آدرس)."""
    address = (
        db.query(CustomerAddress)
        .filter(
            CustomerAddress.id == address_id,
            CustomerAddress.customer_id == customer.id,
            CustomerAddress.tenant_id == tenant.id,
        )
        .first()
    )
    if address is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="آدرس یافت نشد",
        )
    db.delete(address)
    db.commit()
    return None
