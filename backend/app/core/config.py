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
    # WeChat credentials remain server-side. Unconfigured code login returns 503.\n    wechat_appid: str | None = None\n    wechat_appsecret: SecretStr | None = None\n    # Explicit opt-in for developer-only credentials on loopback; never production.\n    consumer_dev_auth_enabled: bool = False\n    # Merchant login is disabled until a strong key is set in backend/.env.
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
