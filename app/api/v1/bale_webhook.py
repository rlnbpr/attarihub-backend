from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.bale.handlers import BaleHandler
from app.core.config import get_settings
from app.db.session import get_db
from app.services.notify_service import get_bale_client

router = APIRouter(prefix="/bale", tags=["bale"])


@router.post("/webhook")
async def bale_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_bale_secret: str | None = Header(default=None),
):
    """دریافت آپدیت بات بله via webhook (اختیاری؛ polling بدون دامنه هم کار می‌کند).

    اگر BALE_WEBHOOK_SECRET تنظیم شود، هدر X-Bale-Secret باید همان مقدار باشد.
    """
    settings = get_settings()
    if settings.bale_webhook_secret and x_bale_secret != settings.bale_webhook_secret:
        raise HTTPException(status_code=401, detail="invalid webhook secret")
    update = await request.json()
    client = get_bale_client()
    handler = BaleHandler(client)
    handler.handle_update(db, update)
    return {"ok": True}
