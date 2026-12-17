from sqlalchemy import select

from app.bale.handlers import BTN_ADMIN, BTN_CART, BTN_PRODUCTS, BaleHandler
from app.models import Customer, Order, Product, Tenant
from app.services import catalog_service

ADMIN_ID = 9001
CUSTOMER_ID = 7001


class FakeBaleClient:
    """کلاینت جعلی بات برای تست بدون شبکه."""

    def __init__(self):
        self.token = "123456:test-token"
        self.configured = True
        self.messages = []  # (chat_id, text, reply_markup)
        self.photos = []
        self.edits = []

    def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append((chat_id, text, reply_markup))
        return {"ok": True}

    def send_photo(self, chat_id, photo, caption=None, reply_markup=None):
        self.photos.append((chat_id, photo, caption))
        return {"ok": True}

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.edits.append((chat_id, message_id, text))
        return {"ok": True}

    def answer_callback_query(self, callback_query_id, text=None):
        return {"ok": True}

    def get_file(self, file_id):
        return {"file_path": "x.jpg"}

    def last_text(self) -> str:
        return self.messages[-1][1] if self.messages else ""


def msg(bale_id: int, text: str = "", photo=None):
    m = {"message_id": 1, "from": {"id": bale_id, "first_name": "تست"}, "chat": {"id": bale_id}, "text": text}
    if photo:
        m["photo"] = [{"file_id": photo}]
        m["text"] = ""
    return {"update_id": 1, "message": m}


def cb(bale_id: int, data: str):
    return {
        "update_id": 2,
        "callback_query": {
            "id": "cb1",
            "from": {"id": bale_id},
            "message": {"message_id": 10, "chat": {"id": bale_id}},
            "data": data,
        },
    }


def test_customer_purchase_flow_and_admin_verify(db):
    tenant = db.scalar(select(Tenant))
    product = catalog_service.create_product(
        db, name="محصول فلو بات تست", price_toman=30000, unit_label="بسته ۵۰ گرمی",
        stock_quantity=10, tenant=tenant,
    )
    fake = FakeBaleClient()
    handler = BaleHandler(fake)  # type: ignore[arg-type]

    handler.handle_update(db, msg(CUSTOMER_ID, "/start"))
    assert "AttariHub" in fake.last_text()

    handler.handle_update(db, msg(CUSTOMER_ID, BTN_PRODUCTS))
    assert "انتخاب کنید" in fake.last_text()
    assert product.name in str(fake.messages[-1][2])  # نام محصول روی دکمه‌های اینلاین است

    handler.handle_update(db, cb(CUSTOMER_ID, f"prod:{product.slug}"))
    assert "افزودن به سبد" in fake.last_text() or fake.edits

    # هنوز حساب متصل نیست → درخواست موبایل/ایمیل
    handler.handle_update(db, cb(CUSTOMER_ID, "cart:add"))
    assert "همان شماره موبایل" in fake.last_text()

    handler.handle_update(db, msg(CUSTOMER_ID, "09127000001"))
    assert any("متصل شد" in text for _chat, text, _markup in fake.messages)
    assert "سبد خرید شما" in fake.last_text()  # ادامه خودکار: افزودن به سبد و نمایش سبد

    customer = db.scalar(select(Customer).where(Customer.bale_user_id == str(CUSTOMER_ID)))
    assert customer is not None and customer.phone == "09127000001"

    handler.handle_update(db, cb(CUSTOMER_ID, "cart:checkout"))
    handler.handle_update(db, msg(CUSTOMER_ID, "مشتری بات تست"))
    handler.handle_update(db, msg(CUSTOMER_ID, "09127000001"))
    handler.handle_update(db, msg(CUSTOMER_ID, "مشهد، خیابان تست، پلاک ۲، آدرس کامل پستی"))
    assert "خلاصه سفارش" in fake.last_text()

    handler.handle_update(db, cb(CUSTOMER_ID, "checkout:confirm"))
    assert "شماره سفارش" in fake.last_text()
    order_number = None
    for line in fake.last_text().splitlines():
        if line.startswith("شماره سفارش:"):
            order_number = line.split(":", 1)[1].strip()
    assert order_number
    order = db.scalar(select(Order).where(Order.order_number == order_number))
    assert order.channel == "bale_bot"
    assert order.grand_total_toman == 30000 + 50000

    handler.handle_update(db, cb(CUSTOMER_ID, f"receipt:{order_number}"))
    handler.handle_update(db, msg(CUSTOMER_ID, "BOT-TRACK-1"))
    assert "ثبت شد" in fake.last_text()
    db.refresh(order)
    assert order.payment_status == "pending_verification"

    # کاربر عادی نمی‌تواند وارد مدیریت شود
    handler.handle_update(db, cb(CUSTOMER_ID, "admin:add"))
    assert "در دسترس نیست" in fake.last_text()

    # ادمین پرداخت را تأیید می‌کند و موجودی کسر می‌شود
    handler.handle_update(db, msg(ADMIN_ID, "/start"))
    handler.handle_update(db, cb(ADMIN_ID, f"verify:{order_number}"))
    db.refresh(order)
    db.refresh(product)
    assert order.payment_status == "verified"
    assert order.status == "paid"
    assert product.stock_quantity == 9


def test_admin_add_product_flow(db):
    tenant = db.scalar(select(Tenant))
    fake = FakeBaleClient()
    handler = BaleHandler(fake)  # type: ignore[arg-type]

    handler.handle_update(db, msg(ADMIN_ID, BTN_ADMIN))
    handler.handle_update(db, cb(ADMIN_ID, "admin:add"))
    handler.handle_update(db, msg(ADMIN_ID, "آویشن شیرازی تست"))
    handler.handle_update(db, msg(ADMIN_ID, "۱۲۳۰۰۰"))  # اعداد فارسی
    handler.handle_update(db, msg(ADMIN_ID, "بسته ۱۰۰ گرمی"))
    handler.handle_update(db, msg(ADMIN_ID, "توضیحات آویشن برای تست بات"))
    handler.handle_update(db, msg(ADMIN_ID, "۵"))
    handler.handle_update(db, msg(ADMIN_ID, "-"))
    assert "پیش‌نمایش" in fake.last_text()

    handler.handle_update(db, cb(ADMIN_ID, "admin:create_confirm"))
    product = db.scalar(select(Product).where(Product.name == "آویشن شیرازی تست"))
    assert product is not None
    assert product.tenant_id == tenant.id  # وصل به تنانت پیش‌فرض
    assert product.price_toman == 123000
    assert product.stock_quantity == 5


def test_admin_change_price_flow(db):
    tenant = db.scalar(select(Tenant))
    product = catalog_service.create_product(
        db, name="محصول تغییر قیمت تست", price_toman=10000, unit_label="بسته",
        stock_quantity=3, tenant=tenant,
    )
    fake = FakeBaleClient()
    handler = BaleHandler(fake)  # type: ignore[arg-type]

    handler.handle_update(db, cb(ADMIN_ID, f"admin:price:{product.id}"))
    handler.handle_update(db, msg(ADMIN_ID, "25000"))
    handler.handle_update(db, cb(ADMIN_ID, "admin:price_confirm"))
    db.refresh(product)
    assert product.price_toman == 25000


def test_link_existing_web_account_by_email(db):
    from app.services import auth_service

    tenant = db.scalar(select(Tenant))
    web_customer = auth_service.find_or_create_by_email(db, tenant, "link-test@example.com")
    fake = FakeBaleClient()
    handler = BaleHandler(fake)  # type: ignore[arg-type]

    handler.handle_update(db, msg(7002, BTN_CART))
    handler.handle_update(db, msg(7002, "link-test@example.com"))
    db.refresh(web_customer)
    assert web_customer.bale_user_id == "7002"
