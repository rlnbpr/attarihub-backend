"""محدودکننده نرخ ارسال رسید پرداخت برای هر مشتری.

پذیرش بیشتر از ۲ رسید در دقیقه برای هر مشتری مسدود می‌شود.
منبع در حافظه RAM نگه‌داشته می‌شود (فاز ۱).
"""

from collections import defaultdict
from datetime import datetime, timezone, timedelta


class ReceiptRateLimiter:
    """ثبت و بررسی تعداد رسیدها در یک بازه زمانی مشخص."""

    def __init__(self, max_per_minute: int = 2, window_seconds: int = 60):
        self.max_per_minute = max_per_minute
        self.window_seconds = window_seconds
        self._submissions: dict[int, list[datetime]] = defaultdict(list)

    def check(self, customer_id: int) -> bool:
        """بررسی مجاز بودن ارسال رسید جدید.

        در صورت مجاز بودن، ثبت می‌کند و True برمی‌گرداند؛ در غیر این صورت False.
        """
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(seconds=self.window_seconds)
        submissions = self._submissions[customer_id]
        self._submissions[customer_id] = [s for s in submissions if s > window_start]
        if len(self._submissions[customer_id]) >= self.max_per_minute:
            return False
        self._submissions[customer_id].append(now)
        return True


# یک نمونه shared برای استفاده در کل اپلیکیشن
receipt_rate_limiter = ReceiptRateLimiter(max_per_minute=2, window_seconds=60)
