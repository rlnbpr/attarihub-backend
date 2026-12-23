"""ذخیره‌سازی تصاویر محصول در پوشه CDN (/opt/source/cdn به‌طور پیش‌فرض).

فایل آپلوده با یک نام یکتا (uuid + پسامز) ذخیره می‌شود و نام فایل (بدون مسیر)
در ستون image_url رکورد محصول ذخیره می‌شود. فایل‌ها در /cdn سرو می‌شوند
(یا در صورت تنظیم CDN_URL، از پایه عمومی آن‌ها).
"""

import logging
import os
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

logger = logging.getLogger(__name__)

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
EXT_BY_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}


def _resolve_ext(upload: UploadFile) -> str:
    ct = (upload.content_type or "").lower()
    if ct in EXT_BY_TYPE:
        return EXT_BY_TYPE[ct]
    # fallback: پس‌امز نام اصلی (فقط اگر مجاز باشد)
    ext = Path(upload.filename or "").suffix.lower()
    if ext in ALLOWED_EXT:
        return ext
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="نوع فایل تصویر پشتیبانی نمی‌شود (jpg/jpeg/png/webp/gif/bmp)",
    )


def cdn_directory() -> Path:
    return Path(get_settings().cdn_dir)


def _public_url(filename: str) -> str:
    settings = get_settings()
    base = (settings.cdn_url or "").rstrip("/")
    if base:
        return f"{base}/{filename}"
    return f"/cdn/{filename}"


def save_product_image(upload: UploadFile) -> str:
    """ذخیره عکس در پوشه CDN و برگرداندن نام فایل (آنچه در DB ذخیره می‌شود).

    استثنا: HTTPException 400 اگر نوع/حجم نامعتبر باشد، 500 اگر پوشه قابل نوشتن نباشد.
    """
    ct = (upload.content_type or "").lower()
    if not ct.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="فایل ارسالی یک تصویر نیست",
        )
    ext = _resolve_ext(upload)

    data = upload.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="فایل خالی است")
    max_bytes = get_settings().max_product_image_bytes
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"حجم عکس بیش از حد مجاز است (حداکثر {max_bytes // (1024 * 1024)} مگابایت)",
        )

    filename = f"{uuid.uuid4().hex}{ext}"
    directory = cdn_directory()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.error("cdn_dir create failed dir=%s error=%s", directory, exc)
        raise HTTPException(status_code=500, detail="پوشه آپلود ساخته نشد") from exc
    if not os.access(directory, os.W_OK):
        logger.error("cdn_dir not writable dir=%s", directory)
        raise HTTPException(status_code=500, detail=f"پوشه آپلود قابل نوشتن نیست: {directory}")

    dest = directory / filename
    dest.write_bytes(data)
    logger.info("product_image_saved filename=%s size=%d dir=%s", filename, len(data), directory)
    return filename


def delete_product_image(image_url: str | None) -> None:
    """حذف فایل اگر image_url یک نام فایل خالص (مسیر محلی CDN) باشد.

    اگر مقدار URL کامل یا مسیر دیگر باشد (مثل /assets/...) حذف نمی‌شود.
    """
    if not image_url:
        return
    name = Path(image_url).name
    if name != image_url:  # مسیر/URL دارد → نام فایل خالص نیست
        return
    path = cdn_directory() / name
    try:
        path.unlink(missing_ok=True)
        logger.info("product_image_deleted filename=%s", name)
    except OSError as exc:
        logger.warning("product_image_delete_failed filename=%s error=%s", name, exc)


def image_public_url(image_url: str | None) -> str | None:
    """آدرس عمومی/سرو‌شده عکس برای نمایش.

    اگر image_url یک مسیر سرو می‌شود (/cdn/... یا آدرس کامل) همان برمی‌گردد،
    و اگر نام فایل خالص بود با پیش‌وند /cdn ساخته می‌شود.
    """
    if not image_url:
        return None
    if image_url.startswith(("http://", "https://", "data:")):
        return image_url
    if image_url.startswith("/"):
        return image_url
    return _public_url(image_url)
