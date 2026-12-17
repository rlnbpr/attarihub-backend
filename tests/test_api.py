from sqlalchemy import func, select

from app.models import Customer, Order, Product, Tenant
from app.services import catalog_service


def test_health_and_root(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert client.get("/health").status_code == 200


def test_seed_single_tenant_and_products_connected(db):
    tenants = list(db.scalars(select(Tenant)))
    assert len(tenants) == 1
    tenant = tenants[0]
    assert tenant.slug == "attarihub"

    count = db.scalar(select(func.count(Product.id)).where(Product.tenant_id == tenant.id))
    assert count >= 7
    stray = db.scalar(
        select(func.count(Product.id)).where(Product.tenant_id != tenant.id)
    )
    assert stray == 0


def test_public_products_no_tenant_or_stock_leak(client):
    resp = client.get("/api/v1/products")
    assert resp.status_code == 200
    products = resp.json()
    assert len(products) >= 7
    for p in products:
        assert "tenant_id" not in p
        assert "stock_quantity" not in p
        assert p["price_toman"] > 0
        assert "is_available" in p
    first_slug = products[0]["slug"]
    detail = client.get(f"/api/v1/products/{first_slug}")
    assert detail.status_code == 200
    assert detail.json()["slug"] == first_slug
    assert client.get("/api/v1/products/no-such-slug").status_code == 404


def test_shop_settings(client):
    resp = client.get("/api/v1/shop/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["shipping_method"] == "postal"
    assert data["shipping_fee_toman"] == 50000


def test_phone_login_and_me(client):
    resp = client.post("/api/v1/auth/phone", json={"phone": "+98 912 0000 002"})
    assert resp.status_code == 200, resp.text
    tokens = resp.json()
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["phone"] == "09120000002"
    assert me.json()["phone_verified"] is False  # بدون OTP در فاز ۱

    bad = client.post("/api/v1/auth/phone", json={"phone": "123"})
    assert bad.status_code == 400


def test_email_login_dev_token_flow(client):
    req = client.post("/api/v1/auth/email/request", json={"email": "Buyer@Example.com"})
    assert req.status_code == 200, req.text
    dev_token = req.json().get("dev_token")
    assert dev_token  # Resend در تست پیکربندی نشده و حالت توسعه فعال است

    verify = client.post(
        "/api/v1/auth/email/verify",
        json={"email": "buyer@example.com", "token": dev_token},
    )
    assert verify.status_code == 200, verify.text
    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {verify.json()['access_token']}"},
    )
    assert me.json()["email"] == "buyer@example.com"
    assert me.json()["email_verified"] is True

    # توکن یک‌بارمصرف است
    again = client.post(
        "/api/v1/auth/email/verify",
        json={"email": "buyer@example.com", "token": dev_token},
    )
    assert again.status_code == 400


def test_cart_and_order_web_flow(client, auth_headers, db):
    products = client.get("/api/v1/products").json()
    product = next(p for p in products if p["is_available"])
    assert product["stock_quantity"] if "stock_quantity" in product else True

    # سبد
    add = client.post(
        "/api/v1/cart/items",
        json={"product_slug": product["slug"], "quantity": 2},
        headers=auth_headers,
    )
    assert add.status_code == 200, add.text
    assert add.json()["subtotal_toman"] == product["price_toman"] * 2

    # سفارش از سبد
    order_resp = client.post(
        "/api/v1/orders",
        json={
            "shipping_address": {
                "full_name": "مشتری تست",
                "phone": "09120000001",
                "address": "تهران، خیابان تست، پلاک ۱، واحد ۲",
            }
        },
        headers=auth_headers,
    )
    assert order_resp.status_code == 201, order_resp.text
    order = order_resp.json()
    assert order["order_number"].startswith("AH-")
    assert order["subtotal_toman"] == product["price_toman"] * 2
    assert order["shipping_total_toman"] == 50000
    assert order["grand_total_toman"] == order["subtotal_toman"] + 50000
    assert order["status"] == "pending_payment"
    assert order["channel"] == "web"
    assert "tenant_id" not in order

    # سبد بعد از ثبت سفارش خالی است
    cart = client.get("/api/v1/cart", headers=auth_headers).json()
    assert cart["items"] == []

    # رسید پرداخت
    receipt = client.post(
        f"/api/v1/orders/{order['order_number']}/payment-receipt",
        json={"tracking_code": "TRACK123"},
        headers=auth_headers,
    )
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["payment_status"] == "pending_verification"

    dup = client.post(
        f"/api/v1/orders/{order['order_number']}/payment-receipt",
        json={"tracking_code": "TRACK124"},
        headers=auth_headers,
    )
    assert dup.status_code == 400

    # سفارش مشتری دیگر قابل مشاهده نیست
    other = client.post("/api/v1/auth/phone", json={"phone": "09120000003"})
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.get(f"/api/v1/orders/{order['order_number']}", headers=other_headers).status_code == 404
    assert client.get("/api/v1/orders", headers=auth_headers).status_code == 200


def test_order_requires_auth_and_stock(client, db):
    assert client.get("/api/v1/orders").status_code == 401

    tenant = db.scalar(select(Tenant))
    product = catalog_service.create_product(
        db, name="محصول کم‌موجودی تست", price_toman=10000, unit_label="بسته تستی",
        stock_quantity=1, tenant=tenant,
    )
    login = client.post("/api/v1/auth/phone", json={"phone": "09120000004"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    resp = client.post(
        "/api/v1/orders",
        json={
            "items": [{"product_id": product.id, "quantity": 5}],
            "shipping_address": {
                "full_name": "مشتری تست", "phone": "09120000004",
                "address": "تهران، آدرس کامل برای تست سفارش",
            },
        },
        headers=headers,
    )
    assert resp.status_code == 400


def test_new_product_defaults_to_default_tenant(db):
    tenant = db.scalar(select(Tenant))
    product = catalog_service.create_product(
        db, name="زیره تست تنانت", price_toman=42000, unit_label="بسته ۱۰۰ گرمی",
        stock_quantity=7,
    )
    assert product.tenant_id == tenant.id
    assert product.slug


def test_payment_verification_deducts_stock(db):
    from app.services import order_service

    tenant = db.scalar(select(Tenant))
    product = catalog_service.create_product(
        db, name="محصول کسر موجودی تست", price_toman=20000, unit_label="بسته تستی",
        stock_quantity=5, tenant=tenant,
    )
    customer = db.scalar(select(Customer).where(Customer.phone == "09120000005"))
    if customer is None:
        customer = Customer(tenant_id=tenant.id, phone="09120000005")
        db.add(customer)
        db.commit()
        db.refresh(customer)

    order = order_service.create_order(
        db, tenant=tenant, customer=customer, lines=[(product, 2)],
        shipping_address={"full_name": "تست", "phone": "09120000005", "address": "آدرس کامل تست"},
        channel="web",
    )
    order_service.submit_payment_receipt(db, order=order, tracking_code="T-VERIFY-1")
    order_service.verify_payment(db, order=order, verified_by="bale:9001")
    db.refresh(product)
    db.refresh(order)
    assert product.stock_quantity == 3
    assert order.status == "paid"
    assert order.payment_status == "verified"
    assert db.scalar(select(Order.id).where(Order.order_number == order.order_number)) is not None
