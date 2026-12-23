from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"
    debug: bool = False

    database_url: str = "sqlite:///./attarihub.db"

    jwt_secret_key: str = "change-me-to-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 60 * 24 * 7
    jwt_refresh_expire_minutes: int = 60 * 24 * 30

    default_tenant_slug: str = "attarihub"
    default_tenant_name: str = "AttariHub"

    default_shipping_fee_toman: int = 50000
    card_to_card_number: str = ""
    card_to_card_owner_name: str = ""
    support_contact: str = ""
    bale_bot_url: str = ""

    resend_api_key: str = ""
    resend_from_email: str = "AttariHub <onboarding@resend.dev>"
    auth_dev_expose_token: bool = True

    bale_bot_token: str = ""
    # alias‌های رایج نام متغیر توکن بات
    bale_token: str = ""
    bale_webhook_secret: str = ""
    admin_bale_ids: str = ""

    cors_allow_origins: str = "*"

    # پوشه/CDN برای تصاویر محصولات آپلودشده (سرو می‌شود در /cdn)
    cdn_dir: str = "/opt/source/cdn/attarihub"
    # پایه URL عمومی تصاویر؛ اگر خالی است، از مسیر /cdn سرو می‌شود
    cdn_url: str = ""
    max_product_image_bytes: int = 5 * 1024 * 1024  # ۵ مگابایت

    @property
    def bale_token_value(self) -> str:
        return (self.bale_bot_token or self.bale_token or "").strip()

    @property
    def admin_bale_id_set(self) -> set[str]:
        raw = self.admin_bale_ids or ""
        return {part.strip() for part in raw.replace(";", ",").split(",") if part.strip()}

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def cors_origins(self) -> list[str]:
        if self.cors_allow_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
