"""اجرای بات بله با long polling — فقط با BALE_BOT_TOKEN در .env.

اجرای از پوشه back-end:
    python -m app.bale.polling
یا:
    python run_bale_bot.py
"""

import logging
import sys
import time
from pathlib import Path

from app.core.config import get_settings
from app.db.session import SessionLocal, init_db
from app.services.bale_client import BaleClient, BaleApiError
from app.services.tenant_service import seed_default_tenant
from app.bale.handlers import BaleHandler

_LOG_DIR = Path(__file__).resolve().parents[2] / "log"
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG_FILE = _LOG_DIR / "backend.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(_LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("bale.polling")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # کنسول ویندوز
    except Exception:
        pass
    settings = get_settings()
    token = settings.bale_token_value
    if not token:
        print("خطا: BALE_BOT_TOKEN در فایل .env تنظیم نشده است.")
        print("توکن را از بات‌پدر @botfather در بله بگیرید و در .env بنویسید:")
        print("BALE_BOT_TOKEN=<token>")
        return 2

    init_db()
    db = SessionLocal()
    try:
        seed_default_tenant(db)
    finally:
        db.close()

    client = BaleClient(token)
    try:
        me = client.get_me()
        logger.info("بات متصل شد: %s", me)
        client.delete_webhook()
    except BaleApiError as exc:
        print(f"خطا در اتصال به بله (توکن را بررسی کنید): {exc}")
        return 2

    handler = BaleHandler(client)
    offset: int | None = None
    logger.info("polling شروع شد؛ برای توقف Ctrl+C")
    while True:
        try:
            updates = client.get_updates(offset=offset, timeout_sec=30)
        except Exception as exc:  # noqa: BLE001
            logger.warning("getUpdates خطا داد، ۳ ثانیه صبر: %s", exc)
            time.sleep(3)
            continue
        for update in updates:
            uid = update.get("update_id")
            if isinstance(uid, int):
                offset = uid + 1
            db = SessionLocal()
            try:
                handler.handle_update(db, update)
            except Exception:  # noqa: BLE001
                logger.exception("خطا در پردازش آپدیت %s", uid)
                db.rollback()
            finally:
                db.close()


if __name__ == "__main__":
    sys.exit(main())
