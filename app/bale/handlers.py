"""منطق بات بله AttariHub — کانال گفت‌وگو روی سرویس‌های مشترک بک‌اند.

هم polling (getUpdates) و هم webhook از همین هندلر استفاده می‌کنند؛ فقط توکن بات لازم است.
حالت گفت‌وگو سمت سرور در جدول bale_conversation_state نگه داشته می‌شود.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.utils import format_toman, mask_identifier, normalize_phone, parse_int_fa
from app.models import BaleConversationState, Customer, Order, Product, Tenant
from app.services import auth_service, cart_service, catalog_service, order_service
from app.services.bale_client import BaleClient
from app.services.notify_service import notify_admins, notify_customer
from app.services.tenant_service import get_default_tenant, shop_settings

logger = logging.getLogger("bale.handlers")

BTN_PRODUCTS = "🛍 مشاهده محصولات"
BTN_CART = "🧺 سبد خرید من"
BTN_ORDERS = "📦 سفارش‌های من"
BTN_ACCOUNT = "👤 حساب من"
BTN_SUPPORT = "☎️ پشتیبانی"
BTN_ADMIN = "🛠 مدیریت فروشگاه"
BTN_CANCEL = "❌ لغو"

STATUS_FA = {
    "pending_payment": "در انتظار پرداخت",
    "paid": "پرداخت تأیید شد",
    "processing": "در حال آماده‌سازی",
    "shipped": "ارسال پستی شد",
    "delivered": "تحویل داده شد",
    "cancelled": "لغو شده",
}
PAYMENT_FA = {
    "unpaid": "پرداخت نشده",
    "pending_verification": "در انتظار تأیید پرداخت",
    "verified": "پرداخت تأیید شده",
    "rejected": "پرداخت رد شده",
}


def inline(rows: list[list[tuple[str, str]]]) -> dict:
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": data} for text, data in row] for row in rows
        ]
    }


def reply_keyboard(admin: bool) -> dict:
    rows = [
        [{"text": BTN_PRODUCTS}],
        [{"text": BTN_CART}, {"text": BTN_ORDERS}],
        [{"text": BTN_ACCOUNT}, {"text": BTN_SUPPORT}],
    ]
    if admin:
        rows.append([{"text": BTN_ADMIN}])
    return {"keyboard": rows, "resize_keyboard": True}


class BaleHandler:
    def __init__(self, client: BaleClient):
        self.client = client

    # ---------- ابزار ارسال ----------
    def _send(self, chat_id, text: str, reply_markup: dict | None = None) -> None:
        try:
            self.client.send_message(chat_id, text, reply_markup=reply_markup)
        except Exception as exc:  # noqa: BLE001
            logger.warning("bale sendMessage failed chat=%s: %s", chat_id, exc)

    def _edit_or_send(self, chat_id, message_id, text: str, reply_markup: dict | None = None) -> None:
        if message_id:
            try:
                self.client.edit_message_text(chat_id, message_id, text, reply_markup=reply_markup)
                return
            except Exception as exc:  # noqa: BLE001
                logger.debug("editMessageText failed, sending new: %s", exc)
        self._send(chat_id, text, reply_markup=reply_markup)

    def _answer(self, callback_id: str, text: str | None = None) -> None:
        try:
            self.client.answer_callback_query(callback_id, text)
        except Exception as exc:  # noqa: BLE001
            logger.debug("answerCallbackQuery failed: %s", exc)

    # ---------- state ----------
    def _state_row(self, db: Session, tenant_id: int, bale_id: str) -> BaleConversationState:
        row = db.scalar(
            select(BaleConversationState).where(
                BaleConversationState.tenant_id == tenant_id,
                BaleConversationState.bale_user_id == bale_id,
            )
        )
        if row is None:
            row = BaleConversationState(tenant_id=tenant_id, bale_user_id=bale_id, state=None, data={})
            db.add(row)
            db.commit()
            db.refresh(row)
        return row

    def _set_state(self, db: Session, tenant_id: int, bale_id: str, state: str | None, data: dict | None = None) -> None:
        row = self._state_row(db, tenant_id, bale_id)
        row.state = state
        row.data = data or {}
        db.commit()

    def _clear_state(self, db: Session, tenant_id: int, bale_id: str) -> None:
        row = self._state_row(db, tenant_id, bale_id)
        row.state = None
        row.data = {}
        db.commit()

    def _get_state(self, db: Session, tenant_id: int, bale_id: str) -> tuple[str | None, dict]:
        row = self._state_row(db, tenant_id, bale_id)
        return row.state, dict(row.data or {})

    # ---------- کمکی‌ها ----------
    def _is_admin(self, bale_id: str) -> bool:
        return bale_id in get_settings().admin_bale_id_set

    def _customer(self, db: Session, tenant: Tenant, bale_id: str) -> Customer | None:
        return auth_service.get_customer_by_bale_id(db, tenant.id, bale_id)

    def _require_customer(self, db: Session, tenant: Tenant, bale_id: str, chat_id, pending: dict | None = None) -> Customer | None:
        customer = self._customer(db, tenant, bale_id)
        if customer is not None:
            return customer
        self._set_state(db, tenant.id, bale_id, "link_account", pending or {})
        self._send(
            chat_id,
            "برای ادامه خرید، لطفاً همان شماره موبایل یا ایمیلی را که در وب‌سایت AttariHub ثبت کرده‌اید وارد کنید:\n"
            "مثال: 09123456789  یا  you@example.com\n"
            f"({BTN_CANCEL} برای انصراف)",
        )
        return None

    def _main_menu(self, chat_id, bale_id: str, text: str | None = None) -> None:
        welcome = text or (
            "به AttariHub خوش آمدید 🌿\n"
            "خرید از وب‌سایت و همین بات انجام می‌شود؛ پرداخت کارت‌به‌کارت است و ارسال پستی انجام می‌شود (هزینه ارسال با مشتری)."
        )
        self._send(chat_id, welcome, reply_markup=reply_keyboard(self._is_admin(bale_id)))

    def _product_detail_text(self, product: Product, qty: int = 1) -> str:
        stock = "موجود" if product.stock_quantity > 0 else "ناموجود"
        return (
            f"{product.name}\n"
            f"قیمت: {format_toman(product.price_toman)} ({product.unit_label})\n"
            f"وضعیت: {stock}\n"
            f"تعداد: {qty}\n\n"
            f"{product.description or ''}"
        ).strip()

    def _show_product(self, db: Session, tenant: Tenant, bale_id: str, chat_id, product: Product,
                      qty: int = 1, message_id: int | None = None) -> None:
        text = self._product_detail_text(product, qty)
        rows: list[list[tuple[str, str]]] = []
        if product.stock_quantity > 0:
            rows.append([("➖", "qty:dec"), (f"تعداد: {qty}", "qty:noop"), ("➕", "qty:inc")])
            rows.append([("🧺 افزودن به سبد", "cart:add")])
        if self._is_admin(bale_id):
            rows.append([("✏️ ویرایش محصول", f"admin:edit:{product.id}")])
        rows.append([("🛍 مشاهده محصولات", "products:back")])
        markup = inline(rows)
        self._set_state(db, tenant.id, bale_id, "product_detail", {"slug": product.slug, "qty": qty})
        logger.info(
            "product_detail shown tenant_id=%s bale_id=%s product_id=%s slug=%s qty=%d is_admin=%s",
            tenant.id, bale_id, product.id, product.slug, qty, self._is_admin(bale_id),
        )
        image = product.image_url or ""
        # فقط عکس اینترنتی یا فایل بله قابل ارسال است؛ مسیر محلی وب (/assets/...) در بله نمایش داده نمی‌شود.
        if image and not message_id and (image.startswith("bale-file:") or image.startswith("http")):
            photo = image[len("bale-file:"):] if image.startswith("bale-file:") else image
            try:
                self.client.send_photo(chat_id, photo, caption=text[:1000], reply_markup=markup)
                return
            except Exception as exc:  # noqa: BLE001
                logger.debug("sendPhoto failed, falling back to text: %s", exc)
        self._edit_or_send(chat_id, message_id, text, reply_markup=markup)

    def _show_product_list(self, db: Session, tenant: Tenant, chat_id, message_id: int | None = None) -> None:
        products = catalog_service.list_active_products(db, tenant.id)
        if not products:
            self._edit_or_send(chat_id, message_id, "در حال حاضر محصولی برای نمایش وجود ندارد.")
            logger.info("product_list empty tenant_id=%s chat_id=%s", tenant.id, chat_id)
            return
        rows: list[list[tuple[str, str]]] = []
        for p in products:
            label = f"{p.name} — {format_toman(p.price_toman)}"
            if p.stock_quantity <= 0:
                label += " (ناموجود)"
            rows.append([(label, f"prod:{p.slug}")])
        logger.info("product_list shown tenant_id=%s chat_id=%s product_count=%d", tenant.id, chat_id, len(products))
        self._edit_or_send(chat_id, message_id, "محصولات AttariHub را انتخاب کنید:", reply_markup=inline(rows))

    def _cart_text_and_markup(self, db: Session, tenant: Tenant, customer: Customer) -> tuple[str, dict]:
        lines = cart_service.cart_lines(db, tenant.id, customer.id)
        if not lines:
            return "سبد خرید شما خالی است؛ از منوی محصولات انتخاب کنید.", inline([[("🛍 مشاهده محصولات", "products:back")]])
        parts = ["سبد خرید شما:"] 
        rows: list[list[tuple[str, str]]] = []
        for p, qty in lines:
            parts.append(f"• {p.name} ({p.unit_label}) × {qty} = {format_toman(p.price_toman * qty)}")
            rows.append([
                ("➖", f"cart:dec:{p.id}"),
                (f"{p.name} × {qty}", "qty:noop"),
                ("➕", f"cart:inc:{p.id}"),
                ("🗑", f"cart:del:{p.id}"),
            ])
        parts.append(f"\nجمع اقلام: {format_toman(cart_service.cart_subtotal(lines))}")
        parts.append("هزینه ارسال پستی هنگام ثبت سفارش اضافه می‌شود.")
        rows.append([("✅ ثبت سفارش", "cart:checkout")])
        return "\n".join(parts), inline(rows)

    def _show_cart(self, db: Session, tenant: Tenant, customer: Customer, chat_id, message_id: int | None = None) -> None:
        text, markup = self._cart_text_and_markup(db, tenant, customer)
        self._edit_or_send(chat_id, message_id, text, reply_markup=markup)

    def _order_detail_text(self, order: Order, admin_view: bool = False) -> str:
        lines = [
            f"شماره سفارش: {order.order_number}",
            f"وضعیت: {STATUS_FA.get(order.status, order.status)}",
            f"وضعیت پرداخت: {PAYMENT_FA.get(order.payment_status, order.payment_status)}",
            f"کانال ثبت: {'بات بله' if order.channel == 'bale_bot' else 'وب‌سایت'}",
            "",
            "اقلام:",
        ]
        for i in order.items:
            lines.append(f"• {i.name} ({i.unit_label}) × {i.quantity} = {format_toman(i.total_price_toman)}")
        lines += [
            "",
            f"جمع اقلام: {format_toman(order.subtotal_toman)}",
            f"هزینه ارسال پستی: {format_toman(order.shipping_total_toman)}",
            f"مبلغ قابل پرداخت: {format_toman(order.grand_total_toman)}",
        ]
        if order.tracking_code:
            lines.append(f"کد رهگیری پستی: {order.tracking_code}")
        addr = order.shipping_address or {}
        if addr:
            lines.append(f"\nتحویل گیرنده: {addr.get('full_name', '')} — {addr.get('phone', '')}")
            lines.append(f"آدرس: {addr.get('address', '')}")
        if admin_view and order.payments:
            lines.append("\nرسیدها:")
            for p in order.payments:
                lines.append(f"• {p.status} — کد پیگیری: {p.tracking_code or '-'} — فایل رسید: {p.receipt_file_id or '-'}")
        return "\n".join(lines)

    def _payment_instructions(self, db: Session, tenant: Tenant, order: Order) -> str:
        s = shop_settings(db, tenant)
        card = s["card_to_card_number"] or "(شماره کارت در تنظیمات فروشگاه ثبت نشده است)"
        owner = s["card_to_card_owner_name"]
        return (
            f"سفارش شما ثبت شد ✅\nشماره سفارش: {order.order_number}\n\n"
            f"مبلغ قابل پرداخت: {format_toman(order.grand_total_toman)}\n"
            f"(اقلام: {format_toman(order.subtotal_toman)} + ارسال پستی: {format_toman(order.shipping_total_toman)})\n\n"
            f"لطفاً کارت‌به‌کارت کنید به:\n{card}" + (f"\nبه نام: {owner}" if owner else "") +
            f"\n\nپس از پرداخت، کد پیگیری یا عکس رسید را با دکمه «ثبت رسید پرداخت» ارسال کنید تا ادمین دستی تطبیق دهد."
        )

    def _show_orders(self, db: Session, tenant: Tenant, customer: Customer, chat_id, message_id: int | None = None) -> None:
        orders = order_service.list_customer_orders(db, tenant.id, customer.id)[:10]
        if not orders:
            self._edit_or_send(chat_id, message_id, "هنوز سفارشی ندارید.")
            return
        rows = [
            [(f"{o.order_number} — {format_toman(o.grand_total_toman)} — {STATUS_FA.get(o.status, o.status)}",
              f"order:view:{o.order_number}")]
            for o in orders
        ]
        self._edit_or_send(chat_id, message_id, "سفارش‌های شما:", reply_markup=inline(rows))

    # ---------- ورودی اصلی ----------
    def handle_update(self, db: Session, update: dict) -> None:
        if not isinstance(update, dict):
            return
        tenant = get_default_tenant(db)
        if "callback_query" in update and update["callback_query"]:
            self._handle_callback(db, tenant, update["callback_query"])
        elif "message" in update and update["message"]:
            self._handle_message(db, tenant, update["message"])

    def _handle_message(self, db: Session, tenant: Tenant, message: dict) -> None:
        user = message.get("from") or {}
        bale_id = str(user.get("id") or "")
        chat = message.get("chat") or {}
        chat_id = chat.get("id") or bale_id
        if not bale_id:
            return
        text = (message.get("text") or "").strip()
        photo_list = message.get("photo") or []
        photo_file_id = None
        if photo_list:
            try:
                photo_file_id = photo_list[-1].get("file_id")
            except Exception:
                photo_file_id = None

        if text in ("/start", "/menu"):
            self._clear_state(db, tenant.id, bale_id)
            self._main_menu(chat_id, bale_id)
            logger.info("menu opened tenant_id=%s bale_id=%s chat_id=%s", tenant.id, bale_id, chat_id)
            return
        if text in ("/cancel", BTN_CANCEL):
            self._clear_state(db, tenant.id, bale_id)
            self._main_menu(chat_id, bale_id, text="عملیات لغو شد.")
            logger.info("cancel pressed tenant_id=%s bale_id=%s chat_id=%s", tenant.id, bale_id, chat_id)
            return

        # دکمه‌های ناوبری اصلی منو باید هرگاه کلیک شوند، هر حالت قبلی را بازمی‌کنند
        if text in (BTN_PRODUCTS, BTN_CART, BTN_ORDERS, BTN_ACCOUNT, BTN_SUPPORT, BTN_ADMIN):
            self._clear_state(db, tenant.id, bale_id)

        state, data = self._get_state(db, tenant.id, bale_id)
        if state:
            handled = self._handle_state(db, tenant, bale_id, chat_id, state, data, text, photo_file_id)
            if handled:
                return

        if text == BTN_PRODUCTS:
            self._show_product_list(db, tenant, chat_id)
            logger.info("btn_products tenant_id=%s bale_id=%s chat_id=%s", tenant.id, bale_id, chat_id)
        elif text == BTN_CART:
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer:
                self._show_cart(db, tenant, customer, chat_id)
        elif text == BTN_ORDERS:
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer:
                self._show_orders(db, tenant, customer, chat_id)
        elif text == BTN_ACCOUNT:
            customer = self._customer(db, tenant, bale_id)
            if customer:
                ident = customer.email or customer.phone or "-"
                self._send(
                    chat_id,
                    f"حساب شما در AttariHub متصل است ✅\nشناسه: {mask_identifier(ident)}\n"
                    "سفارش‌های وب و بات شما یکی است.",
                    reply_markup=reply_keyboard(self._is_admin(bale_id)),
                )
            else:
                self._require_customer(db, tenant, bale_id, chat_id)
        elif text == BTN_SUPPORT:
            s = shop_settings(db, tenant)
            contact = s.get("support_contact") or "از طریق همین بات پیام دهید؛ ادمین فروشگاه پاسخ می‌دهد."
            self._send(chat_id, f"پشتیبانی AttariHub: {contact}")
        elif text == BTN_ADMIN:
            if not self._is_admin(bale_id):
                self._send(chat_id, "این بخش در دسترس نیست.")
            else:
                self._show_admin_menu(chat_id)
        elif text:
            self._send(chat_id, "متوجه نشدم؛ از منوی پایین گزینه‌ای را انتخاب کنید.", reply_markup=reply_keyboard(self._is_admin(bale_id)))
        elif photo_file_id:
            self._send(chat_id, "عکس دریافت شد.")

    # ---------- state machine متنی ----------
    def _handle_state(self, db: Session, tenant: Tenant, bale_id: str, chat_id,
                      state: str, data: dict, text: str, photo_file_id: str | None) -> bool:
        if state == "link_account":
            try:
                customer = auth_service.link_bale_customer(
                    db, tenant, bale_user_id=bale_id, identifier=text,
                )
            except ValueError as exc:
                self._send(chat_id, f"{exc}\nدوباره تلاش کنید یا {BTN_CANCEL} را بزنید.")
                return True
            self._clear_state(db, tenant.id, bale_id)
            ident = customer.email or customer.phone or ""
            self._send(chat_id, f"حساب شما متصل شد ✅ ({mask_identifier(ident)})\nاز این پس لازم نیست دوباره وارد کنید.")
            logger.info("account_linked tenant_id=%s bale_id=%s customer_id=%s ident=%s", tenant.id, bale_id, customer.id, ident)
            # ادامه اقدام معلق
            if data.get("pending_product_slug"):
                product = catalog_service.get_product_by_slug(db, tenant.id, data["pending_product_slug"])
                if product is not None:
                    try:
                        cart_service.add_item(db, tenant, customer, product, int(data.get("pending_qty") or 1))
                        self._show_cart(db, tenant, customer, chat_id)
                    except ValueError as exc:
                        self._send(chat_id, str(exc))
                return True
            if data.get("pending_checkout"):
                self._set_state(db, tenant.id, bale_id, "checkout_name", {})
                self._send(chat_id, "نام و نام خانوادگی تحویل‌گیرنده را وارد کنید:")
                return True
            self._main_menu(chat_id, bale_id)
            return True

        if state == "checkout_name":
            if len(text) < 2:
                self._send(chat_id, "نام را کامل وارد کنید:")
                return True
            data["full_name"] = text
            self._set_state(db, tenant.id, bale_id, "checkout_phone", data)
            self._send(chat_id, "شماره موبایل تماس (برای تحویل) را وارد کنید:")
            return True
        if state == "checkout_phone":
            phone = normalize_phone(text)
            if not phone:
                self._send(chat_id, "شماره موبایل نامعتبر است؛ مثال: 09123456789")
                return True
            data["phone"] = phone
            self._set_state(db, tenant.id, bale_id, "checkout_address", data)
            self._send(chat_id, "آدرس کامل پستی را وارد کنید:")
            return True
        if state == "checkout_address":
            if len(text) < 10:
                self._send(chat_id, "آدرس را کامل‌تر وارد کنید (حداقل ۱۰ نویسه):")
                return True
            data["address"] = text
            customer = self._customer(db, tenant, bale_id)
            if customer is None:
                self._clear_state(db, tenant.id, bale_id)
                self._require_customer(db, tenant, bale_id, chat_id, pending={"pending_checkout": True})
                return True
            lines = cart_service.cart_lines(db, tenant.id, customer.id)
            if not lines:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "سبد خرید خالی است.")
                return True
            s = shop_settings(db, tenant)
            subtotal = cart_service.cart_subtotal(lines)
            summary = "\n".join(
                [f"• {p.name} × {q} = {format_toman(p.price_toman * q)}" for p, q in lines]
                + ["", f"جمع اقلام: {format_toman(subtotal)}",
                   f"هزینه ارسال پستی: {format_toman(int(s['shipping_fee_toman']))}",
                   f"مبلغ قابل پرداخت: {format_toman(subtotal + int(s['shipping_fee_toman']))}",
                   f"\nتحویل گیرنده: {data.get('full_name')} — {data.get('phone')}",
                   f"آدرس: {data.get('address')}"]
            )
            self._set_state(db, tenant.id, bale_id, "checkout_confirm", data)
            self._send(chat_id, f"خلاصه سفارش:\n{summary}", reply_markup=inline([[("✅ تأیید و ثبت سفارش", "checkout:confirm")], [("❌ لغو", "cancel:state")]]))
            return True
        if state == "checkout_confirm":
            self._send(chat_id, "لطفاً با دکمه تأیید ثبت کنید یا لغو را بزنید.")
            return True

        if state == "receipt_tracking":
            order_number = data.get("order_number")
            order = order_service.get_order_by_number(db, tenant.id, order_number or "")
            customer = self._customer(db, tenant, bale_id)
            if order is None or customer is None or order.customer_id != customer.id:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "سفارش یافت نشد.")
                return True
            try:
                if photo_file_id:
                    order_service.submit_payment_receipt(db, order=order, receipt_file_id=str(photo_file_id))
                    desc = "عکس رسید"
                elif text:
                    order_service.submit_payment_receipt(db, order=order, tracking_code=text)
                    desc = text
                else:
                    self._send(chat_id, "کد پیگیری را به‌صورت متن وارد کنید یا عکس رسید بفرستید:")
                    return True
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return True
            self._clear_state(db, tenant.id, bale_id)
            logger.info(
                "receipt_submitted tenant_id=%s customer_id=%s order_number=%s desc=%s chat_id=%s",
                tenant.id, customer.id, order_number, desc, chat_id,
            )
            self._send(chat_id, "رسید شما ثبت شد و پس از تطبیق دستی ادمین، پرداخت تأیید می‌شود. 🙏")
            notify_admins(f"رسید پرداخت ثبت شد\nشماره سفارش: {order.order_number}\nمبلغ: {format_toman(order.grand_total_toman)}\nرسید: {desc}", client=self.client)
            return True

        # --- مراحل ادمین ---
        if state.startswith("admin_add_"):
            return self._admin_add_step(db, tenant, bale_id, chat_id, state, data, text, photo_file_id)
        if state == "admin_change_price":
            new_price = parse_int_fa(text)
            if new_price is None or new_price <= 0:
                self._send(chat_id, "قیمت نامعتبر است. قیمت را به تومان و به‌صورت عدد صحیح مثبت وارد کنید:")
                return True
            product = catalog_service.get_product_by_id(db, tenant.id, int(data.get("product_id") or 0), include_deleted=True)
            if product is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "محصول یافت نشد.")
                return True
            data["new_value"] = new_price
            self._set_state(db, tenant.id, bale_id, state, data)
            self._send(chat_id, f"قیمت «{product.name}»: {format_toman(product.price_toman)} ← {format_toman(new_price)}",
                       reply_markup=inline([[("✅ ثبت قیمت", "admin:price_confirm")], [("❌ لغو", "cancel:state")]]))
            return True
        if state == "admin_change_stock":
            new_stock = parse_int_fa(text)
            if new_stock is None or new_stock < 0:
                self._send(chat_id, "موجودی نامعتبر است. عدد صحیح صفر یا بیشتر وارد کنید:")
                return True
            product = catalog_service.get_product_by_id(db, tenant.id, int(data.get("product_id") or 0), include_deleted=True)
            if product is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "محصول یافت نشد.")
                return True
            data["new_value"] = new_stock
            self._set_state(db, tenant.id, bale_id, state, data)
            self._send(chat_id, f"موجودی «{product.name}»: {product.stock_quantity} ← {new_stock}",
                       reply_markup=inline([[("✅ ثبت موجودی", "admin:stock_confirm")], [("❌ لغو", "cancel:state")]]))
            return True
        if state == "admin_change_desc":
            product = catalog_service.get_product_by_id(db, tenant.id, int(data.get("product_id") or 0), include_deleted=True)
            if product is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "محصول یافت نشد.")
                return True
            data["new_value"] = text
            self._set_state(db, tenant.id, bale_id, state, data)
            self._send(chat_id, f"توضیحات تازه «{product.name}» ثبت شود؟", reply_markup=inline([[("✅ ثبت توضیحات", "admin:desc_confirm")], [("❌ لغو", "cancel:state")]]))
            return True
        if state == "admin_change_name":
            if len(text.strip()) < 2:
                self._send(chat_id, "نام محصول باید حداقل ۲ نویسه باشد. نام تازه را وارد کنید:")
                return True
            product = catalog_service.get_product_by_id(db, tenant.id, int(data.get("product_id") or 0), include_deleted=True)
            if product is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "محصول یافت نشد.")
                return True
            data["new_value"] = text.strip()
            self._set_state(db, tenant.id, bale_id, state, data)
            self._send(chat_id, f"نام تازه «{product.name}» ← {data['new_value']} ثبت شود؟",
                       reply_markup=inline([[("✅ ثبت نام", "admin:name_confirm")], [("❌ لغو", "cancel:state")]]))
            return True
        if state == "admin_reject_reason":
            order = order_service.get_order_by_number(db, tenant.id, data.get("order_number") or "")
            if order is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "سفارش یافت نشد.")
                return True
            reason = None if text in ("-", "ندارد") else text
            try:
                order_service.reject_payment(db, order=order, reason=reason, verified_by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return True
            self._clear_state(db, tenant.id, bale_id)
            self._send(chat_id, f"پرداخت سفارش {order.order_number} رد شد.", reply_markup=reply_keyboard(True))
            cust = db.get(Customer, order.customer_id)
            notify_customer(db, cust, f"پرداخت سفارش {order.order_number} تأیید نشد.\n"
                                       + (f"دلیل: {reason}\n" if reason else "")
                                       + "می‌توانید از «سفارش‌های من» رسید تازه ثبت کنید.", client=self.client)
            return True
        if state == "admin_ship_tracking":
            order = order_service.get_order_by_number(db, tenant.id, data.get("order_number") or "")
            if order is None:
                self._clear_state(db, tenant.id, bale_id)
                self._send(chat_id, "سفارش یافت نشد.")
                return True
            tracking = None if text == "-" else text
            try:
                order_service.mark_shipped(db, order=order, tracking_code=tracking, by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return True
            self._clear_state(db, tenant.id, bale_id)
            msg = f"سفارش {order.order_number} ارسال پستی شد 📦"
            if tracking:
                msg += f"\nکد رهگیری پستی: {tracking}"
            self._send(chat_id, msg, reply_markup=reply_keyboard(True))
            notify_customer(db, db.get(Customer, order.customer_id), msg, client=self.client)
            return True
        if state == "product_detail":
            # متن آزاد در این مرحله نادیده گرفته می‌شود؛ کاربر باید دکمه بزند
            self._send(chat_id, "برای انتخاب تعداد و افزودن به سبد، از دکمه‌های پیام محصول استفاده کنید.")
            return True
        return False

    def _admin_add_step(self, db, tenant, bale_id, chat_id, state, data, text, photo_file_id) -> bool:
        step = state[len("admin_add_"):]
        if step == "name":
            if len(text) < 2:
                self._send(chat_id, "نام محصول را وارد کنید:")
                return True
            data["name"] = text
            self._set_state(db, tenant.id, bale_id, "admin_add_price", data)
            self._send(chat_id, "قیمت را به تومان وارد کنید (عدد صحیح مثبت):")
        elif step == "price":
            price = parse_int_fa(text)
            if price is None or price <= 0:
                self._send(chat_id, "قیمت نامعتبر است. قیمت را به تومان و عدد صحیح مثبت وارد کنید:")
                return True
            data["price_toman"] = price
            self._set_state(db, tenant.id, bale_id, "admin_add_unit", data)
            self._send(chat_id, "واحد فروش را وارد کنید؛ مثال: بسته ۵۰ گرمی")
        elif step == "unit":
            if not text:
                self._send(chat_id, "واحد فروش را وارد کنید:")
                return True
            data["unit_label"] = text
            self._set_state(db, tenant.id, bale_id, "admin_add_description", data)
            self._send(chat_id, "توضیحات محصول را وارد کنید:")
        elif step == "description":
            data["description"] = text
            self._set_state(db, tenant.id, bale_id, "admin_add_stock", data)
            self._send(chat_id, "موجودی را وارد کنید (عدد صحیح، صفر یا بیشتر):")
        elif step == "stock":
            stock = parse_int_fa(text)
            if stock is None or stock < 0:
                self._send(chat_id, "موجودی نامعتبر است. عدد صحیح صفر یا بیشتر وارد کنید:")
                return True
            data["stock_quantity"] = stock
            self._set_state(db, tenant.id, bale_id, "admin_add_photo", data)
            self._send(chat_id, "عکس محصول را ارسال کنید، یا «-» بنویسید تا بدون عکس ثبت شود:")
        elif step == "photo":
            if photo_file_id:
                data["image_url"] = f"bale-file:{photo_file_id}"
            elif text in ("-", "بدون عکس"):
                data["image_url"] = None
            elif text.startswith("http://") or text.startswith("https://"):
                data["image_url"] = text
            else:
                self._send(chat_id, "عکس بفرستید، یا «-» بنویسید، یا لینک عکس (http) وارد کنید:")
                return True
            self._set_state(db, tenant.id, bale_id, "admin_add_confirm", data)
            preview = (
                f"پیش‌نمایش محصول:\nنام: {data.get('name')}\nقیمت: {format_toman(int(data.get('price_toman') or 0))}\n"
                f"واحد فروش: {data.get('unit_label')}\nموجودی: {data.get('stock_quantity')}\n"
                f"توضیحات: {(data.get('description') or '')[:200]}\nعکس: {'دارد' if data.get('image_url') else 'ندارد'}"
            )
            self._send(chat_id, preview, reply_markup=inline([[("✅ ثبت محصول", "admin:create_confirm")], [("❌ لغو", "cancel:state")]]))
        elif step == "confirm":
            self._send(chat_id, "برای ثبت، دکمه «ثبت محصول» را بزنید.")
        return True

    # ---------- callback ----------
    def _handle_callback(self, db: Session, tenant: Tenant, cb: dict) -> None:
        user = cb.get("from") or {}
        bale_id = str(user.get("id") or "")
        chat_id = (cb.get("message") or {}).get("chat", {}).get("id") or bale_id
        message_id = (cb.get("message") or {}).get("message_id")
        data = cb.get("data") or ""
        logger.info(
            "callback_received bale_id=%s chat_id=%s data=%r state=%s",
            bale_id, chat_id, data, self._get_state(db, tenant.id, bale_id)[0],
        )
        self._answer(cb.get("id", ""))

        if data == "qty:noop":
            return
        if data == "cancel:state":
            self._clear_state(db, tenant.id, bale_id)
            self._main_menu(chat_id, bale_id, text="عملیات لغو شد.")
            return
        if data == "products:back":
            self._clear_state(db, tenant.id, bale_id)
            self._show_product_list(db, tenant, chat_id, message_id)
            return
        if data.startswith("prod:"):
            slug = data[len("prod:"):]
            product = catalog_service.get_product_by_slug(db, tenant.id, slug)
            if product is None:
                self._send(chat_id, "این محصول در دسترس نیست.")
                logger.warning("product_not_found tenant_id=%s slug=%s bale_id=%s", tenant.id, slug, bale_id)
                return
            self._show_product(db, tenant, bale_id, chat_id, product, qty=1, message_id=message_id)
            return
        if data.startswith("admin:edit:"):
            if not self._is_admin(bale_id):
                self._send(chat_id, "این بخش در دسترس نیست.")
                return
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            logger.info("admin_edit_product bale_id=%s product_id=%s chat_id=%s", bale_id, pid, chat_id)
            self._admin_product_view(db, tenant, bale_id, chat_id, product, message_id)
            return
        if data in ("qty:inc", "qty:dec"):
            _state, sdata = self._get_state(db, tenant.id, bale_id)
            slug = sdata.get("slug")
            product = catalog_service.get_product_by_slug(db, tenant.id, slug or "")
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            qty = int(sdata.get("qty") or 1)
            qty = qty + 1 if data == "qty:inc" else qty - 1
            qty = max(1, min(qty, max(1, product.stock_quantity)))
            self._show_product(db, tenant, bale_id, chat_id, product, qty=qty, message_id=message_id)
            return
        if data == "cart:add":
            _state, sdata = self._get_state(db, tenant.id, bale_id)
            product = catalog_service.get_product_by_slug(db, tenant.id, sdata.get("slug") or "")
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            qty = int(sdata.get("qty") or 1)
            customer = self._require_customer(db, tenant, bale_id, chat_id, pending={"pending_product_slug": product.slug, "pending_qty": qty})
            if customer is None:
                return
            try:
                cart_service.add_item(db, tenant, customer, product, qty)
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            self._clear_state(db, tenant.id, bale_id)
            logger.info(
                "cart_add tenant_id=%s customer_id=%s product_id=%s qty=%d chat_id=%s",
                tenant.id, customer.id, product.id, qty, chat_id,
            )
            self._send(chat_id, f"«{product.name}» به سبد اضافه شد ✅")
            self._show_cart(db, tenant, customer, chat_id)
            return
        if data.startswith("cart:"):
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer is None:
                return
            if data == "cart:checkout":
                lines = cart_service.cart_lines(db, tenant.id, customer.id)
                if not lines:
                    self._send(chat_id, "سبد خرید خالی است.")
                    return
                self._set_state(db, tenant.id, bale_id, "checkout_name", {})
                self._send(chat_id, "نام و نام خانوادگی تحویل‌گیرنده را وارد کنید:")
                return
            _kind, action, pid = data.split(":", 2)
            try:
                pid_int = int(pid)
                if action == "inc":
                    lines = dict((p.id, q) for p, q in cart_service.cart_lines(db, tenant.id, customer.id))
                    cart_service.set_quantity(db, tenant, customer, pid_int, lines.get(pid_int, 0) + 1)
                elif action == "dec":
                    lines = dict((p.id, q) for p, q in cart_service.cart_lines(db, tenant.id, customer.id))
                    cart_service.set_quantity(db, tenant, customer, pid_int, max(0, lines.get(pid_int, 0) - 1))
                elif action == "del":
                    cart_service.remove_item(db, tenant.id, customer.id, pid_int)
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            logger.info(
                "cart_updated tenant_id=%s customer_id=%s product_id=%s action=%s chat_id=%s",
                tenant.id, customer.id, pid_int, action, chat_id,
            )
            self._show_cart(db, tenant, customer, chat_id, message_id)
            return
        if data == "checkout:confirm":
            _state, sdata = self._get_state(db, tenant.id, bale_id)
            customer = self._require_customer(db, tenant, bale_id, chat_id, pending={"pending_checkout": True})
            if customer is None:
                return
            address = {
                "full_name": sdata.get("full_name", ""),
                "phone": sdata.get("phone", ""),
                "address": sdata.get("address", ""),
            }
            try:
                order = order_service.create_order_from_items(
                    db, tenant=tenant, customer=customer, raw_items=[], shipping_address=address, channel="bale_bot"
                )
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            self._clear_state(db, tenant.id, bale_id)
            logger.info(
                "order_created tenant_id=%s customer_id=%s order_number=%s grand_total=%d channel=bale_bot chat_id=%s",
                tenant.id, customer.id, order.order_number, order.grand_total_toman, chat_id,
            )
            self._send(
                chat_id,
                self._payment_instructions(db, tenant, order),
                reply_markup=inline([[("🧾 ثبت رسید پرداخت", f"receipt:{order.order_number}")],
                                     [("📦 سفارش‌های من", f"order:view:{order.order_number}")]]),
            )
            notify_admins(
                f"سفارش جدید در بات بله ثبت شد\nشماره سفارش: {order.order_number}\n"
                f"مبلغ کل: {format_toman(order.grand_total_toman)} (شامل ارسال {format_toman(order.shipping_total_toman)})",
                client=self.client,
            )
            return
        if data.startswith("order:view:"):
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer is None:
                return
            number = data[len("order:view:"):]
            order = order_service.get_customer_order(db, tenant.id, customer.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            rows: list[list[tuple[str, str]]] = []
            if order.payment_status in ("unpaid", "rejected"):
                rows.append([("🧾 ثبت رسید پرداخت", f"receipt:{order.order_number}")])
            rows.append([("📦 همه سفارش‌های من", "orders:back")])
            self._edit_or_send(chat_id, message_id, self._order_detail_text(order), reply_markup=inline(rows) if rows else None)
            return
        if data == "orders:back":
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer:
                self._show_orders(db, tenant, customer, chat_id, message_id)
            return
        if data.startswith("receipt:"):
            customer = self._require_customer(db, tenant, bale_id, chat_id)
            if customer is None:
                return
            number = data[len("receipt:"):]
            order = order_service.get_customer_order(db, tenant.id, customer.id, number)
            if order is None or order.status == "cancelled":
                self._send(chat_id, "امکان ثبت رسید برای این سفارش نیست.")
                return
            self._set_state(db, tenant.id, bale_id, "receipt_tracking", {"order_number": number})
            self._send(chat_id, f"برای سفارش {number}، کد پیگیری تراکنش را به‌صورت متن بفرستید یا عکس رسید ارسال کنید:\n({BTN_CANCEL} برای انصراف)")
            return

        # --- ادمین ---
        if data.startswith("admin:") or data.startswith(("verify:", "reject:", "receipt:approve:", "receipt:reject:", "processing:", "ship:", "deliver:", "cancelorder:", "cancelconfirm:")):
            if not self._is_admin(bale_id):
                self._send(chat_id, "این بخش در دسترس نیست.")
                return
            self._handle_admin_callback(db, tenant, bale_id, chat_id, message_id, data)
            return

        self._send(chat_id, "این گزینه در دسترس نیست.")

    def _show_admin_menu(self, chat_id, message_id: int | None = None) -> None:
        text = "مدیریت فروشگاه 🛠 (فقط ادمین)"
        rows = [
            [("➕ افزودن محصول", "admin:add")],
            [("📋 محصولات (مدیریت)", "admin:products")],
            [("📦 سفارش‌های در انتظار", "admin:orders")],
        ]
        self._edit_or_send(chat_id, message_id, text, reply_markup=inline(rows))

    def _admin_product_view(self, db, tenant, bale_id, chat_id, product: Product, message_id: int | None = None) -> None:
        text = (
            f"{product.name}\nSKU: {product.sku}\nقیمت: {format_toman(product.price_toman)}\n"
            f"واحد فروش: {product.unit_label}\nموجودی: {product.stock_quantity}\n"
            f"فعال: {'بله' if product.is_active else 'خیر'}\n\n{product.description or ''}"
        )
        rows = [
            [("💲 تغییر قیمت", f"admin:price:{product.id}"), ("📦 تغییر موجودی", f"admin:stock:{product.id}")],
            [("✏️ تغییر نام", f"admin:name:{product.id}"), ("✏️ تغییر توضیحات", f"admin:desc:{product.id}")],
            [("⏯ فعال/غیرفعال", f"admin:toggle:{product.id}"), ("🗑 حذف", f"admin:delete:{product.id}")],
            [("📋 همه محصولات", "admin:products")],
        ]
        self._edit_or_send(chat_id, message_id, text, reply_markup=inline(rows))

    def _admin_order_view(self, db, tenant, chat_id, order: Order, message_id: int | None = None) -> None:
        text = self._order_detail_text(order, admin_view=True)
        rows: list[list[tuple[str, str]]] = []
        if order.payment_status == "pending_verification":
            rows.append([("✅ تأیید پرداخت", f"verify:{order.order_number}"), ("❌ رد پرداخت", f"reject:{order.order_number}")])
        if order.payment_status == "verified" and order.status == "paid":
            rows.append([("📦 در حال آماده‌سازی", f"processing:{order.order_number}")])
        if order.status == "processing":
            rows.append([("🚚 ارسال پستی شد", f"ship:{order.order_number}")])
        if order.status == "shipped":
            rows.append([("✅ تحویل داده شد", f"deliver:{order.order_number}")])
        if order.status not in ("delivered", "cancelled") and order.payment_status != "verified":
            rows.append([("لغو سفارش", f"cancelorder:{order.order_number}")])
        rows.append([("📦 سفارش‌های در انتظار", "admin:orders")])
        self._edit_or_send(chat_id, message_id, text, reply_markup=inline(rows))

    def _handle_admin_callback(self, db, tenant, bale_id, chat_id, message_id, data: str) -> None:
        if data == "admin:menu":
            self._show_admin_menu(chat_id, message_id)
            logger.info("admin_menu opened bale_id=%s chat_id=%s", bale_id, chat_id)
        elif data == "admin:add":
            self._set_state(db, tenant.id, bale_id, "admin_add_name", {})
            self._send(chat_id, f"افزودن محصول جدید — قدم ۱ از ۶\nنام محصول را وارد کنید:\n({BTN_CANCEL} برای لغو)")
        elif data == "admin:create_confirm":
            _state, sdata = self._get_state(db, tenant.id, bale_id)
            try:
                product = catalog_service.create_product(
                    db,
                    tenant=tenant,  # همیشه تنانت پیش‌فرض
                    name=str(sdata.get("name") or ""),
                    price_toman=int(sdata.get("price_toman") or 0),
                    unit_label=str(sdata.get("unit_label") or ""),
                    description=str(sdata.get("description") or ""),
                    image_url=sdata.get("image_url"),
                    stock_quantity=int(sdata.get("stock_quantity") or 0),
                    admin_bale_id=bale_id,
                )
            except ValueError as exc:
                self._send(chat_id, f"خطا در ثبت محصول: {exc}")
                logger.error("product_create_failed bale_id=%s error=%s", bale_id, exc)
                return
            self._clear_state(db, tenant.id, bale_id)
            logger.info(
                "product_created bale_id=%s admin_bale_id=%s product_id=%s name=%s price=%d stock=%d",
                bale_id, bale_id, product.id, product.name, product.price_toman, product.stock_quantity,
            )
            self._send(chat_id, f"محصول «{product.name}» ثبت شد ✅ و در وب و بات نمایش داده می‌شود.")
            self._admin_product_view(db, tenant, bale_id, chat_id, product)
        elif data == "admin:price_confirm":
            self._apply_admin_change(db, tenant, bale_id, chat_id, "price")
        elif data == "admin:stock_confirm":
            self._apply_admin_change(db, tenant, bale_id, chat_id, "stock")
        elif data == "admin:desc_confirm":
            self._apply_admin_change(db, tenant, bale_id, chat_id, "desc")
        elif data == "admin:name_confirm":
            self._apply_admin_change(db, tenant, bale_id, chat_id, "name")
        elif data == "admin:products":
            products = catalog_service.list_all_products(db, tenant.id)[:15]
            if not products:
                self._edit_or_send(chat_id, message_id, "محصولی ثبت نشده است.")
                return
            rows = [[(f"{p.name} — {format_toman(p.price_toman)} — موجودی {p.stock_quantity}", f"admin:view:{p.id}")] for p in products]
            self._edit_or_send(chat_id, message_id, "محصولات (مدیریت):", reply_markup=inline(rows))
        elif data.startswith("admin:view:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._admin_product_view(db, tenant, bale_id, chat_id, product, message_id)
        elif data.startswith("admin:price:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._set_state(db, tenant.id, bale_id, "admin_change_price", {"product_id": pid})
            self._send(chat_id, f"قیمت فعلی «{product.name}»: {format_toman(product.price_toman)}\nقیمت تازه (تومان) را وارد کنید:")
        elif data.startswith("admin:stock:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._set_state(db, tenant.id, bale_id, "admin_change_stock", {"product_id": pid})
            self._send(chat_id, f"موجودی فعلی «{product.name}»: {product.stock_quantity}\nموجودی تازه را وارد کنید:")
        elif data.startswith("admin:desc:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._set_state(db, tenant.id, bale_id, "admin_change_desc", {"product_id": pid})
            self._send(chat_id, "توضیحات تازه محصول را وارد کنید:")
        elif data.startswith("admin:name:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._set_state(db, tenant.id, bale_id, "admin_change_name", {"product_id": pid})
            self._send(chat_id, f"نام فعلی «{product.name}»\nنام تازه را وارد کنید:")
        elif data.startswith("admin:toggle:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            catalog_service.set_active(db, product, not product.is_active, admin_bale_id=bale_id)
            logger.info(
                "admin_toggle_active bale_id=%s product_id=%s new_is_active=%s",
                bale_id, pid, not product.is_active,
            )
            self._admin_product_view(db, tenant, bale_id, chat_id, product, message_id)
        elif data.startswith("admin:delete_confirm:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            catalog_service.soft_delete(db, product, admin_bale_id=bale_id)
            logger.info("admin_product_deleted bale_id=%s product_id=%s name=%s", bale_id, pid, product.name)
            self._send(chat_id, f"محصول «{product.name}» حذف شد و دیگر به مشتری نمایش داده نمی‌شود.")
            self._show_admin_menu(chat_id)
        elif data.startswith("admin:delete:"):
            pid = int(data.split(":")[-1])
            product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
            if product is None:
                self._send(chat_id, "محصول یافت نشد.")
                return
            self._send(chat_id, f"آیا از حذف «{product.name}» مطمئن هستید؟ (حذف منطقی؛ سوابق سفارش حفظ می‌شود)",
                       reply_markup=inline([[("🗑 بله، حذف کن", f"admin:delete_confirm:{pid}")], [("❌ لغو", "admin:menu")]]))
        elif data == "admin:orders":
            orders = order_service.list_pending_orders(db, tenant.id)[:15]
            if not orders:
                self._edit_or_send(chat_id, message_id, "سفارش در انتظاری وجود ندارد.")
                return
            rows = [[(f"{o.order_number} — {format_toman(o.grand_total_toman)} — {PAYMENT_FA.get(o.payment_status, o.payment_status)} ({'بات' if o.channel == 'bale_bot' else 'وب'})",
                      f"admin:order:{o.order_number}")] for o in orders]
            self._edit_or_send(chat_id, message_id, "سفارش‌های در انتظار:", reply_markup=inline(rows))
        elif data.startswith("admin:order:"):
            number = data[len("admin:order:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            self._admin_order_view(db, tenant, chat_id, order, message_id)
        elif data.startswith("verify:"):
            number = data[len("verify:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            try:
                order_service.verify_payment(db, order=order, verified_by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            logger.info("admin_payment_verified bale_id=%s order_number=%s", bale_id, number)
            self._send(chat_id, f"پرداخت سفارش {number} تأیید شد ✅ موجودی کسر شد.")
            notify_customer(db, db.get(Customer, order.customer_id),
                            f"پرداخت سفارش {number} تأیید شد ✅\nدر حال آماده‌سازی و ارسال پستی است.", client=self.client)
            self._admin_order_view(db, tenant, chat_id, order, message_id)
        elif data.startswith("reject:"):
            number = data[len("reject:"):]
            self._set_state(db, tenant.id, bale_id, "admin_reject_reason", {"order_number": number})
            self._send(chat_id, "دلیل رد پرداخت را وارد کنید، یا «-» بنویسید:")
        elif data.startswith("receipt:approve:"):
            number = data[len("receipt:approve:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            try:
                order_service.verify_payment(db, order=order, verified_by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            logger.info("receipt_approved bale_id=%s order_number=%s", bale_id, number)
            self._send(chat_id, f"پرداخت سفارش {number} تأیید شد ✅ موجودی کسر شد.")
            notify_customer(db, db.get(Customer, order.customer_id),
                            f"پرداخت سفارش {number} توسط ادمین تأیید شد ✅\nسفارش در حال آماده‌سازی و ارسال پستی است.", client=self.client)
            self._admin_order_view(db, tenant, chat_id, order, message_id)
        elif data.startswith("receipt:reject:"):
            number = data[len("receipt:reject:"):]
            self._set_state(db, tenant.id, bale_id, "admin_reject_reason", {"order_number": number})
            self._send(chat_id, "دلیل رد رسید را وارد کنید، یا «-» بنویسید:")
        elif data.startswith("processing:"):
            number = data[len("processing:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            try:
                order_service.mark_processing(db, order=order, by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            logger.info("admin_order_processing bale_id=%s order_number=%s", bale_id, number)
            self._send(chat_id, f"سفارش {number} در حال آماده‌سازی است.")
            notify_customer(db, db.get(Customer, order.customer_id), f"سفارش {number} در حال آماده‌سازی است 📦", client=self.client)
            self._admin_order_view(db, tenant, chat_id, order, message_id)
        elif data.startswith("ship:"):
            number = data[len("ship:"):]
            self._set_state(db, tenant.id, bale_id, "admin_ship_tracking", {"order_number": number})
            self._send(chat_id, "کد رهگیری پستی را وارد کنید، یا «-» بنویسید تا بعداً ثبت شود:")
        elif data.startswith("deliver:"):
            number = data[len("deliver:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            order_service.mark_delivered(db, order=order, by=f"bale:{bale_id}")
            logger.info("admin_order_delivered bale_id=%s order_number=%s", bale_id, number)
            self._send(chat_id, f"سفارش {number} تحویل داده شد ✅")
            notify_customer(db, db.get(Customer, order.customer_id), f"سفارش {number} تحویل داده شد ✅", client=self.client)
            self._admin_order_view(db, tenant, chat_id, order, message_id)
        elif data.startswith("cancelorder:"):
            number = data[len("cancelorder:"):]
            self._send(chat_id, f"سفارش {number} لغو شود؟",
                       reply_markup=inline([[("بله، لغو کن", f"cancelconfirm:{number}")], [("❌ لغو", f"admin:order:{number}")]]))
        elif data.startswith("cancelconfirm:"):
            number = data[len("cancelconfirm:"):]
            order = order_service.get_order_by_number(db, tenant.id, number)
            if order is None:
                self._send(chat_id, "سفارش یافت نشد.")
                return
            try:
                order_service.cancel_order(db, order=order, by=f"bale:{bale_id}")
            except ValueError as exc:
                self._send(chat_id, str(exc))
                return
            logger.info("admin_order_cancelled bale_id=%s order_number=%s", bale_id, number)
            self._send(chat_id, f"سفارش {number} لغو شد.")
            notify_customer(db, db.get(Customer, order.customer_id), f"سفارش {number} لغو شد.", client=self.client)
        else:
            self._send(chat_id, "این گزینه در دسترس نیست.")

    def _apply_admin_change(self, db, tenant, bale_id, chat_id, kind: str) -> None:
        _state, sdata = self._get_state(db, tenant.id, bale_id)
        pid = int(sdata.get("product_id") or 0)
        product = catalog_service.get_product_by_id(db, tenant.id, pid, include_deleted=True)
        if product is None:
            self._clear_state(db, tenant.id, bale_id)
            self._send(chat_id, "محصول یافت نشد.")
            return
        new_value = sdata.get("new_value")
        try:
            if kind == "price":
                old_price = product.price_toman
                catalog_service.update_price(db, product, int(new_value), admin_bale_id=bale_id)
                msg = f"قیمت «{product.name}» به {format_toman(product.price_toman)} تغییر کرد ✅"
                logger.info("admin_price_changed bale_id=%s product_id=%s old_price=%d new_price=%d", bale_id, pid, old_price, product.price_toman)
            elif kind == "stock":
                old_stock = product.stock_quantity
                catalog_service.update_stock(db, product, int(new_value), admin_bale_id=bale_id)
                msg = f"موجودی «{product.name}» به {product.stock_quantity} تغییر کرد ✅"
                logger.info("admin_stock_changed bale_id=%s product_id=%s old_stock=%d new_stock=%d", bale_id, pid, old_stock, product.stock_quantity)
            elif kind == "name":
                old_name = product.name
                catalog_service.update_product(db, product, name=str(new_value), admin_bale_id=bale_id)
                msg = f"نام «{old_name}» به «{product.name}» تغییر کرد ✅"
                logger.info("admin_name_changed bale_id=%s product_id=%s old_name=%r new_name=%r", bale_id, pid, old_name, product.name)
            else:
                old_desc = product.description or ""
                catalog_service.update_description(db, product, str(new_value or ""), admin_bale_id=bale_id)
                msg = f"توضیحات «{product.name}» به‌روز شد ✅"
                logger.info("admin_description_changed bale_id=%s product_id=%s old_desc_len=%d new_desc_len=%d", bale_id, pid, len(old_desc), len(str(new_value or "")))
        except ValueError as exc:
            self._send(chat_id, str(exc))
            return
        self._clear_state(db, tenant.id, bale_id)
        self._send(chat_id, msg, reply_markup=reply_keyboard(True))
