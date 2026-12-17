import os
import tempfile
import uuid
from pathlib import Path

# دیتابیس تست موقت و ایزوله — قبل از هر import از app تنظیم می‌شود
_test_db = Path(tempfile.gettempdir()) / f"attarihub_test_{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db.as_posix()}"
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-attarihub-tests")
os.environ.setdefault("DEFAULT_SHIPPING_FEE_TOMAN", "50000")
os.environ["RESEND_API_KEY"] = ""
os.environ.setdefault("AUTH_DEV_EXPOSE_TOKEN", "true")
os.environ.setdefault("BALE_BOT_TOKEN", "123456:test-token")
os.environ.setdefault("ADMIN_BALE_IDS", "9001")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def auth_headers(client):
    resp = client.post("/api/v1/auth/phone", json={"phone": "09120000001"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
