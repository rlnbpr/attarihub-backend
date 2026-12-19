import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_tenant
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Customer, Order, Tenant
from app.schemas.order import (
    OrderCreateIn,
    OrderOut,
    OrderSummaryOut,
    PaymentReceiptIn,
)
from app.services import order_service
from app.services.bale_client import BaleClient
from app.services.notify_service import notify_admins, get_bale_client
from app.services.receipt_rate_limiter import receipt_rate_limiter

router = APIRouter(prefix="/orders", tags=["orders"])

MAX_RECEIPT_FILE_SIZE = 1 * 1024 * 1024  # 1 مگابایت

logger = logging.getLogger(__name__)


def _order_out(order: Order) -> OrderOut:
    return OrderOut(
        order_number=order.order_number,
        channel=order.channel,
        status=order.status,
        payment_status=order.payment_status,
        subtotal_toman=order.subtotal_toman,
        shipping_total_toman=order.shipping_total_toman,
        grand_total_toman=order.grand_total_toman,
        shipping_method=order.shipping_method,
        shipping_address=order.shipping_address,
        tracking_code=order.tracking_code,
        payment_method=order.payment_method,
        customer_notes=order.customer_notes,
        items=[
            {
                "product_id": i.product_id,
                "sku": i.sku,
                "name": i.name,
                "unit_label": i.unit_label,
                "unit_price_toman": i.unit_price_toman,
                "quantity": i.quantity,
                "total_price_toman": i.total_price_toman,
            }
            for i in order.items
        ],
        payments=[
            {
                "id": p.id,
                "amount_toman": p.amount_toman,
                "method": p.method,
                "tracking_code": p.tracking_code,
                "receipt_file_id": p.receipt_file_id,
                "status": p.status,
                "rejection_reason": p.rejection_reason,
                "created_at": p.created_at,
            }
            for p in order.payments
        ],
        created_at=order.created_at,
        paid_at=order.paid_at,
        shipped_at=order.shipped_at,
        delivered_at=order.delivered_at,
    )


@router.post("", response_model=OrderOut, status_code=201)
def create_order(payload: OrderCreateIn, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
                 customer: Customer = Depends(get_current_customer)):
    raw_items = [
        {"product_slug": i.product_slug, "product_id": i.product_id, "quantity": i.quantity}
        for i in payload.items
    ]
    try:
        order = order_service.create_order_from_items(
            db,
            tenant=tenant,
            customer=customer,
            raw_items=raw_items,
            shipping_address=payload.shipping_address.model_dump(),
            channel="web",
            customer_notes=payload.customer_notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    notify_admins(
        f"سفارش جدید در وب ثبت شد\nشماره سفارش: {order.order_number}\n"
        f"مبلغ کل: {order.grand_total_toman:,} تومان (شامل ارسال {order.shipping_total_toman:,} تومان)"
    )
    return _order_out(order)


@router.get("", response_model=list[OrderSummaryOut])
def list_orders(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
                customer: Customer = Depends(get_current_customer)):
    orders = order_service.list_customer_orders(db, tenant.id, customer.id)
    return [
        OrderSummaryOut(
            order_number=o.order_number,
            channel=o.channel,
            status=o.status,
            payment_status=o.payment_status,
            grand_total_toman=o.grand_total_toman,
            shipping_total_toman=o.shipping_total_toman,
            created_at=o.created_at,
        )
        for o in orders
    ]


@router.get("/{order_number}", response_model=OrderOut)
def get_order(order_number: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant),
              customer: Customer = Depends(get_current_customer)):
    order = order_service.get_customer_order(db, tenant.id, customer.id, order_number)
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش یافت نشد")
    return _order_out(order)


@router.post("/{order_number}/payment-receipt", response_model=OrderOut)
async def submit_receipt(
    order_number: str,
    file: Annotated[UploadFile | None, File()] = None,
    tracking_code: Annotated[str | None, Form()] = None,
    receipt_note: Annotated[str | None, Form()] = None,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    customer: Customer = Depends(get_current_customer),
):
    """ارسال رسید پرداخت با کد پیگیری و/یا تصویر (بزرگترین ۱ مگابایت، حداکثر ۲ رسید در دقیقه)."""
    order = order_service.get_customer_order(db, tenant.id, customer.id, order_number)
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش یافت نشد")

    # محدودیت نرخ: حداکثر ۲ رسید در دقیقه برای هر مشتری
    if not receipt_rate_limiter.check(customer.id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="تعداد رسید‌های ارسالی در یک دقیقه بیش از حد مجاز است. لطفاً بعداً تلاش کنید.",
        )

    receipt_file_id: str | None = None

    if file is not None:
        # بررسی اندازه فایل (حداکثر ۱ مگابایت)
        content = await file.read()
        if len(content) > MAX_RECEIPT_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="حجم فایل ارسالی بیش از ۱ مگابایت است.",
            )

    if not tracking_code and not receipt_note and file is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="کد پیگیری یا عکس رسید یا توضیحات لازم است",
        )

    try:
        order_service.submit_payment_receipt(
            db, order=order, tracking_code=tracking_code, receipt_file_id=receipt_file_id, receipt_note=receipt_note
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.refresh(order)

    # ارسال اطلاعات رسید به ادمین‌ها از طریق بله با دکمه تأیید و رد
    _notify_admins_receipt(db, tenant, customer, order, tracking_code, receipt_note, receipt_file_id)

    return _order_out(order)


def _notify_admins_receipt(
    db: Session,
    tenant: Tenant,
    customer: Customer,
    order: Order,
    tracking_code: str | None,
    receipt_note: str | None,
    receipt_file_id: str | None,
) -> None:
    """ارسال اطلاعات رسید به ادمن‌ها از طریق بله با دکمه‌های تأیید و رد."""
    settings = get_settings()
    if not settings.bale_token_value or not settings.admin_bale_id_set:
        return

    client = get_bale_client()
    text = (
        f"رسید پرداخت جدید\n"
        f"شماره سفارش: {order.order_number}\n"
        f"مصرف‌کننده: {customer.email or customer.phone or '-'}\n"
        f"مبلغ: {order.grand_total_toman:,} تومان\n"
        f"کد پیگیری: {tracking_code or '-'}\n"
        f"توضیحات: {receipt_note or '-'}"
    )
    rows = [
        [
            ("✅ تأیید پرداخت", f"receipt:approve:{order.order_number}"),
            ("❌ رد پرداخت", f"receipt:reject:{order.order_number}"),
        ],
        [
            ("📦 مشاهده سفارش", f"admin:order:{order.order_number}"),
        ],
    ]
    for admin_id in sorted(settings.admin_bale_id_set):
        try:
            client.send_message(admin_id, text, reply_markup={"inline_keyboard": rows})
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify admin %s receipt failed: %s", admin_id, exc)
