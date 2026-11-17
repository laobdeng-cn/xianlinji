"""Typed application settings loaded from backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    postgres_user: str = "xianlinji"
    postgres_password: str
    postgres_db: str = "xianlinji"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    redis_url: str = "redis://127.0.0.1:6379/0"
    # WeChat credentials remain server-side. Unconfigured code login returns 503.
    wechat_appid: str | None = None
    wechat_appsecret: SecretStr | None = None
    # Explicit opt-in for developer-only credentials on loopback; never production.
    consumer_dev_auth_enabled: bool = False
    # Real WeChat Pay is fail-closed until every credential and a public HTTPS callback is configured.
    wechat_pay_enabled: bool = False
    wechat_pay_mchid: str | None = None
    wechat_pay_merchant_serial: str | None = None
    wechat_pay_private_key_path: str | None = None
    wechat_pay_public_key_id: str | None = None
    wechat_pay_public_key_path: str | None = None
    wechat_pay_apiv3_key: SecretStr | None = None
    wechat_pay_notify_url: str | None = None
    # Required for refund submission; must be a dedicated public HTTPS callback.
    wechat_pay_refund_notify_url: str | None = None
    # Merchant login is disabled until a strong key is set in backend/.env.
    jwt_secret: SecretStr | None = None
    jwt_access_minutes: int = Field(default=480, ge=15, le=1440)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
