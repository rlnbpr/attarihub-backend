from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_tenant
from app.db.session import get_db
from app.models import Customer, Order, Tenant
from app.schemas.order import (
    OrderCreateIn,
    OrderOut,
    OrderSummaryOut,
    PaymentReceiptIn,
)
from app.services import order_service
from app.services.notify_service import notify_admins

router = APIRouter(prefix="/orders", tags=["orders"])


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
def submit_receipt(order_number: str, payload: PaymentReceiptIn, db: Session = Depends(get_db),
                   tenant: Tenant = Depends(get_tenant), customer: Customer = Depends(get_current_customer)):
    order = order_service.get_customer_order(db, tenant.id, customer.id, order_number)
    if order is None:
        raise HTTPException(status_code=404, detail="سفارش یافت نشد")
    try:
        order_service.submit_payment_receipt(
            db, order=order, tracking_code=payload.tracking_code, receipt_note=payload.receipt_note
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.refresh(order)
    notify_admins(
        f"رسید پرداخت ثبت شد\nشماره سفارش: {order.order_number}\n"
        f"مبلغ: {order.grand_total_toman:,} تومان\nکد پیگیری اعلامی: {payload.tracking_code}"
    )
    return _order_out(order)
