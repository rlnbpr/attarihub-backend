"""تست آپلود عکس محصول: ساخت با فایل، جایگزینی، نوع نامعتبر، مسیر JSON، مجوز."""

import base64
import re

import pytest

from app.core.security import hash_password
from app.models import Customer, Tenant
from app.services import image_service

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8z8BQDwAEhGQAh17KTwAAAABJRU5ErkJggg=="
)
FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|jpeg|webp|gif|bmp)$")


@pytest.fixture()
def admin(client, db, monkeypatch, tmp_path):
    # هدایت پوشه CDN به یک پوشه موقت برای تست
    monkeypatch.setattr(image_service, "cdn_directory", lambda: tmp_path)
    tenant = db.query(Tenant).first()
    admin = db.query(Customer).filter(Customer.email == "admin-img-test@example.com").one_or_none()
    if admin is None:
        admin = Customer(
            email="admin-img-test@example.com",
            password_hash=hash_password("P@ss123"),
            is_admin=True,
            email_verified=True,
            tenant_id=tenant.id,
        )
        db.add(admin)
        db.commit()
    resp = client.post("/api/v1/auth/login", json={"email": admin.email, "password": "P@ss123"})
    assert resp.status_code == 200, resp.text
    return {"headers": {"Authorization": f"Bearer {resp.json()['access_token']}"}, "cdn": tmp_path}


def _multipart(files, data=None):
    return {"data": data or {}, "files": files}


def test_create_product_with_image(client, admin):
    r = client.post(
        "/api/v1/products",
        headers=admin["headers"],
        data={"name": "با عکس", "price_toman": "200000", "stock_quantity": "5"},
        files={"image": ("a.png", PNG, "image/png")},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    # نام فایل خالص (بدون مسیر) در دیتابیس
    assert FILENAME_RE.match(body["image_url"]), body["image_url"]
    # فایل واقعاً در پوشه CDN ذخیره شده
    assert (admin["cdn"] / body["image_url"]).is_file()
    # آدرس عمومی /cdn
    assert image_service.image_public_url(body["image_url"]) == f"/cdn/{body['image_url']}"


def test_create_product_json_without_image(client, admin):
    r = client.post(
        "/api/v1/products/json",
        headers=admin["headers"],
        json={"name": "بدون عکس", "price_toman": 1000, "stock_quantity": 1},
    )
    assert r.status_code == 201, r.text
    assert r.json()["image_url"] is None


def test_image_replace_and_old_deleted(client, admin):
    r = client.post(
        "/api/v1/products",
        headers=admin["headers"],
        data={"name": "جایگزینی", "price_toman": "1000"},
        files={"image": ("a.png", PNG, "image/png")},
    )
    pid = r.json()["id"]
    old = r.json()["image_url"]
    r2 = client.post(
        f"/api/v1/products/{pid}/image",
        headers=admin["headers"],
        files={"image": ("b.png", PNG, "image/png")},
    )
    assert r2.status_code == 200, r2.text
    new = r2.json()["image_url"]
    assert new != old
    assert not (admin["cdn"] / old).exists(), "فایل قدیمی باید حذف شود"
    assert (admin["cdn"] / new).is_file()


def test_invalid_type_rejected(client, admin):
    r = client.post(
        "/api/v1/products",
        headers=admin["headers"],
        data={"name": "عکس نامعتبر", "price_toman": "1000"},
        files={"image": ("x.txt", b"not an image", "text/plain")},
    )
    assert r.status_code == 400


def test_non_admin_forbidden(client, db, monkeypatch, tmp_path):
    monkeypatch.setattr(image_service, "cdn_directory", lambda: tmp_path)
    tenant = db.query(Tenant).first()
    user = Customer(
        email="user-img-test@example.com",
        password_hash=hash_password("P@ss123"),
        is_admin=False,
        email_verified=True,
        tenant_id=tenant.id,
    )
    db.add(user)
    db.commit()
    resp = client.post("/api/v1/auth/login", json={"email": user.email, "password": "P@ss123"})
    tok = resp.json()["access_token"]
    r = client.post(
        "/api/v1/products",
        headers={"Authorization": f"Bearer {tok}"},
        data={"name": "x", "price_toman": "1"},
        files={"image": ("a.png", PNG, "image/png")},
    )
    assert r.status_code == 403


def test_no_auth_unauthorized(client):
    r = client.post(
        "/api/v1/products",
        data={"name": "x", "price_toman": "1"},
        files={"image": ("a.png", PNG, "image/png")},
    )
    assert r.status_code == 401
