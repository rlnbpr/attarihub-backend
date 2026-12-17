"""کلاینت API بات بله — سازگار با API تلگرام (https://tapi.bale.ai/bot<TOKEN>/METHOD).

فقط BALE_BOT_TOKEN لازم است. هم polling (getUpdates) و هم webhook پشتیبانی می‌شوند.
"""

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class BaleApiError(RuntimeError):
    pass


class BaleClient:
    def __init__(self, token: str, base_url: str = "https://tapi.bale.ai/bot"):
        self.token = (token or "").strip()
        self.base_url = base_url.rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.token)

    def _url(self, method: str) -> str:
        return f"{self.base_url}/{self.token}/{method}"

    def request(self, method: str, payload: dict | None = None, timeout: float = 20.0) -> Any:
        if not self.configured:
            raise BaleApiError("BALE_BOT_TOKEN تنظیم نشده است")
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(self._url(method), json=payload or {})
        try:
            data = resp.json()
        except Exception as exc:
            raise BaleApiError(f"پاسخ نامعتبر از بله ({resp.status_code})") from exc
        if not data.get("ok"):
            raise BaleApiError(f"Bale API {method}: {data.get('description') or data}")
        return data.get("result")

    def get_me(self) -> Any:
        return self.request("getMe", {})

    def get_updates(self, offset: int | None = None, timeout_sec: int = 30) -> list[dict]:
        payload: dict[str, Any] = {"timeout": timeout_sec, "limit": 100}
        if offset is not None:
            payload["offset"] = offset
        result = self.request("getUpdates", payload, timeout=timeout_sec + 15)
        return result or []

    def send_message(self, chat_id: str | int, text: str, reply_markup: dict | None = None) -> Any:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.request("sendMessage", payload)

    def send_photo(self, chat_id: str | int, photo: str, caption: str | None = None,
                   reply_markup: dict | None = None) -> Any:
        payload: dict[str, Any] = {"chat_id": chat_id, "photo": photo}
        if caption:
            payload["caption"] = caption
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.request("sendMessage" if False else "sendPhoto", payload)

    def edit_message_text(self, chat_id: str | int, message_id: int, text: str,
                          reply_markup: dict | None = None) -> Any:
        payload: dict[str, Any] = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.request("editMessageText", payload)

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> Any:
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        return self.request("answerCallbackQuery", payload)

    def get_file(self, file_id: str) -> Any:
        return self.request("getFile", {"file_id": file_id})

    def set_webhook(self, url: str) -> Any:
        return self.request("setWebhook", {"url": url})

    def delete_webhook(self) -> Any:
        return self.request("deleteWebhook", {})

    def get_webhook_info(self) -> Any:
        return self.request("getWebhookInfo", {})
