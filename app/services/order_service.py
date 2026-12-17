import secrets
import string
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import (
    Customer,
    Order,
    OrderChannel,
    OrderItem,
    OrderStatus,
    OrderStatusHistory,
    Payment,
    PaymentStatus,
    PaymentStatusEnum,
    Product,
    Tenant,
)
from app.services import cart_service
from app.services.tenant_service import shop_settings


def _history(db: Session, order: Order, note: str | None = None, created_by: str | None = None) -> None:
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=order.status,
            payment_status=order.payment_status,
            note=note,
            created_by=created_by,
        )
    )


def _generate_order_number(db: Session) -> str:
    suffix_alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
        suffix = "".join(secrets.choice(suffix_alphabet) for _ in range(6))
        candidate = f"AH-{date_part}-{suffix}"
        if not db.scalar(select(Order.id).where(Order.order_number == candidate)):
            return candidate
    raise RuntimeError("ساخت شماره سفارش یکتا ممکن نشد")


def create_order(
    db: Session,
    *,
    tenant: Tenant,
    customer: Customer,
    lines: list[tuple[Product, int]],
    shipping_address: dict,
    channel: str = OrderChannel.web.value,
    customer_notes: str | None = None,
) -> Order:
    """ثبت سفارش با snapshot قیمت/نام/واحد (BR-10). کسر موجودی هنگام تأیید پرداخت (A-06/OQ-05)."""
    if not lines:
        raise ValueError("سبد خرید خالی است")

    subtotal = 0
    for product, qty in lines:
        if product.is_deleted or not product.is_active:
            raise ValueError(f"محصول «{product.name}» در دسترس نیست")
        if qty < 1 or qty > product.stock_quantity:
            raise ValueError(f"موجودی «{product.name}» کافی نیست")

    settings = shop_settings(db, tenant)
    shipping_fee = int(settings["shipping_fee_toman"])
    for product, qty in lines:
        subtotal += product.price_toman * qty

    order = Order(
        tenant_id=tenant.id,
        customer_id=customer.id,
        order_number=_generate_order_number(db),
        channel=channel,
        status=OrderStatus.pending_payment.value,
        payment_status=PaymentStatus.unpaid.value,
        subtotal_toman=subtotal,
        shipping_total_toman=shipping_fee,
        grand_total_toman=subtotal + shipping_fee,
        shipping_method="postal",
        shipping_address=shipping_address,
        payment_method="card_to_card",
        customer_notes=customer_notes,
    )
    db.add(order)
    db.flush()
    for product, qty in lines:
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                unit_label=product.unit_label,
                unit_price_toman=product.price_toman,
                quantity=qty,
                total_price_toman=product.price_toman * qty,
            )
        )
    _history(db, order, note="سفارش ثبت شد")
    db.commit()
    cart_service.clear_cart(db, tenant.id, customer.id)
    db.refresh(order)
    return order


def create_order_from_items(
    db: Session,
    *,
    tenant: Tenant,
    customer: Customer,
    raw_items: list[dict],
    shipping_address: dict,
    channel: str = OrderChannel.web.value,
    customer_notes: str | None = None,
) -> Order:
    if raw_items:
        lines: list[tuple[Product, int]] = []
        seen: dict[int, int] = {}
        for item in raw_items:
            product = cart_service.resolve_product(
                db, tenant.id, item.get("product_slug"), item.get("product_id")
            )
            seen[product.id] = seen.get(product.id, 0) + int(item.get("quantity") or 0)
        for pid, qty in seen.items():
            product = db.get(Product, pid)
            if product is not None:
                lines.append((product, qty))
    else:
        lines = cart_service.cart_lines(db, tenant.id, customer.id)
    return create_order(
        db,
        tenant=tenant,
        customer=customer,
        lines=lines,
        shipping_address=shipping_address,
        channel=channel,
        customer_notes=customer_notes,
    )


def get_order_by_number(db: Session, tenant_id: int, order_number: str) -> Order | None:
    return db.scalar(
        select(Order).where(Order.tenant_id == tenant_id, Order.order_number == order_number)
    )


def get_customer_order(db: Session, tenant_id: int, customer_id: int, order_number: str) -> Order | None:
    return db.scalar(
        select(Order).where(
            Order.tenant_id == tenant_id,
            Order.customer_id == customer_id,
            Order.order_number == order_number,
        )
    )


def list_customer_orders(db: Session, tenant_id: int, customer_id: int) -> list[Order]:
    return list(
        db.scalars(
            select(Order)
            .where(Order.tenant_id == tenant_id, Order.customer_id == customer_id)
            .order_by(Order.id.desc())
        )
    )


def list_recent_orders(db: Session, tenant_id: int, limit: int = 20) -> list[Order]:
    return list(
        db.scalars(
            select(Order).where(Order.tenant_id == tenant_id).order_by(Order.id.desc()).limit(limit)
        )
    )


def list_pending_orders(db: Session, tenant_id: int) -> list[Order]:
    return list(
        db.scalars(
            select(Order)
            .where(
                Order.tenant_id == tenant_id,
                Order.status.in_([OrderStatus.pending_payment.value, OrderStatus.paid.value]),
                Order.payment_status.in_(
                    [PaymentStatus.unpaid.value, PaymentStatus.pending_verification.value, PaymentStatus.rejected.value]
                ),
            )
            .order_by(Order.id.asc())
        )
    )


def submit_payment_receipt(
    db: Session,
    *,
    order: Order,
    tracking_code: str | None = None,
    receipt_file_id: str | None = None,
    receipt_note: str | None = None,
) -> Payment:
    if order.status == OrderStatus.cancelled.value:
        raise ValueError("این سفارش لغو شده است")
    if order.payment_status == PaymentStatus.verified.value:
        raise ValueError("پرداخت این سفارش قبلاً تأیید شده است")
    if order.payment_status == PaymentStatus.pending_verification.value:
        raise ValueError("رسید این سفارش در انتظار بررسی ادمین است")
    if not (tracking_code or receipt_file_id):
        raise ValueError("کد پیگیری یا عکس رسید لازم است")

    payment = Payment(
        tenant_id=order.tenant_id,
        order_id=order.id,
        amount_toman=order.grand_total_toman,
        method="card_to_card",
        tracking_code=tracking_code,
        receipt_file_id=receipt_file_id,
        receipt_note=receipt_note,
        status=PaymentStatusEnum.pending_verification.value,
    )
    db.add(payment)
    order.payment_status = PaymentStatus.pending_verification.value
    _history(db, order, note="رسید پرداخت توسط مشتری ثبت شد")
    db.commit()
    db.refresh(payment)
    return payment


def _latest_pending_payment(db: Session, order_id: int) -> Payment | None:
    return db.scalar(
        select(Payment)
        .where(Payment.order_id == order_id, Payment.status == PaymentStatusEnum.pending_verification.value)
        .order_by(Payment.id.desc())
    )


def verify_payment(db: Session, *, order: Order, verified_by: str | None = None) -> Payment:
    """تأیید دستی ادمین + کسر موجودی در همین تراکنش (A-06). اگر موجودی کافی نباشد رد می‌شود."""
    if order.status == OrderStatus.cancelled.value:
        raise ValueError("سفارش لغو شده است")
    payment = _latest_pending_payment(db, order.id)
    if payment is None:
        raise ValueError("رسید در انتظار تأییدی برای این سفارش نیست")

    items = list(order.items)
    for item in items:
        product = db.get(Product, item.product_id)
        if product is None or item.quantity > product.stock_quantity:
            raise ValueError("موجودی یک یا چند قلم کافی نیست؛ امکان تأیید پرداخت وجود ندارد")

    for item in items:
        product = db.get(Product, item.product_id)
        assert product is not None
        product.stock_quantity -= item.quantity

    payment.status = PaymentStatusEnum.verified.value
    payment.verified_by = verified_by
    payment.verified_at = utcnow()
    payment.rejection_reason = None
    order.payment_status = PaymentStatus.verified.value
    order.status = OrderStatus.paid.value
    order.paid_at = utcnow()
    _history(db, order, note="پرداخت توسط ادمین تأیید شد", created_by=verified_by)
    db.commit()
    db.refresh(payment)
    return payment


def reject_payment(db: Session, *, order: Order, reason: str | None = None, verified_by: str | None = None) -> Payment:
    payment = _latest_pending_payment(db, order.id)
    if payment is None:
        raise ValueError("رسید در انتظار تأییدی برای این سفارش نیست")
    payment.status = PaymentStatusEnum.rejected.value
    payment.verified_by = verified_by
    payment.verified_at = utcnow()
    payment.rejection_reason = reason
    order.payment_status = PaymentStatus.rejected.value
    # وضعیت سفارش در انتظار پرداخت می‌ماند تا مشتری رسید تازه ثبت کند
    order.status = OrderStatus.pending_payment.value
    _history(db, order, note=f"پرداخت رد شد: {reason or ''}", created_by=verified_by)
    db.commit()
    db.refresh(payment)
    return payment


def mark_processing(db: Session, *, order: Order, by: str | None = None) -> Order:
    if order.payment_status != PaymentStatus.verified.value:
        raise ValueError("پرداخت سفارش هنوز تأیید نشده است")
    order.status = OrderStatus.processing.value
    _history(db, order, note="در حال آماده‌سازی", created_by=by)
    db.commit()
    db.refresh(order)
    return order


def mark_shipped(db: Session, *, order: Order, tracking_code: str | None = None, by: str | None = None) -> Order:
    if order.payment_status != PaymentStatus.verified.value:
        raise ValueError("پرداخت سفارش هنوز تأیید نشده است")
    order.status = OrderStatus.shipped.value
    order.shipped_at = utcnow()
    if tracking_code:
        order.tracking_code = tracking_code
    _history(db, order, note="ارسال پستی ثبت شد", created_by=by)
    db.commit()
    db.refresh(order)
    return order


def mark_delivered(db: Session, *, order: Order, by: str | None = None) -> Order:
    order.status = OrderStatus.delivered.value
    order.delivered_at = utcnow()
    _history(db, order, note="تحویل داده شد", created_by=by)
    db.commit()
    db.refresh(order)
    return order


def cancel_order(db: Session, *, order: Order, by: str | None = None) -> Order:
    if order.status in (OrderStatus.delivered.value, OrderStatus.cancelled.value):
        raise ValueError("این سفارش قابل لغو نیست")
    if order.payment_status == PaymentStatus.verified.value:
        # برگشت موجودی پرداخت تأییدشده در فاز ۱ خودکار انجام نمی‌شود؛ ادمین باید دستی بررسی کند
        raise ValueError("پرداخت سفارش تأیید شده است؛ لغو دستی با بررسی ادمین لازم است")
    order.status = OrderStatus.cancelled.value
    order.cancelled_at = utcnow()
    _history(db, order, note="سفارش لغو شد", created_by=by)
    db.commit()
    db.refresh(order)
    return order
