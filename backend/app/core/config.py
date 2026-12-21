"""Typed application settings loaded from backend/.env."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: Literal["development", "staging", "production"] = "development"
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
    # Explicit opt-in for demo/local no-payment wallet top-up; MUST be false in production.
    wallet_demo_topup_enabled: bool = False
    # Explicit opt-in for social gifting until real payment settlement is wired; MUST be false in production.
    social_gift_enabled: bool = False
    # Explicit opt-in for new periodic subscription boxes until automated cycle fulfillment is wired.
    subscription_box_enabled: bool = False
    consumer_sms_gateway_url: str | None = None
    consumer_sms_gateway_token: SecretStr | None = None
    consumer_onboarding_enabled: bool = False
    consumer_membership_open_enabled: bool = False
    consumer_membership_days: int = Field(default=365, ge=1, le=3660)
    private_membership_gate_enabled: bool = False
    private_invite_default_quota: int = Field(default=5, ge=0, le=1000)
    private_invite_welcome_points: int = Field(default=200, ge=0, le=100000)
    private_invite_inviter_points: int = Field(default=300, ge=0, le=100000)
    consumer_points_enabled: bool = False
    consumer_coupon_points_stack_enabled: bool = False
    consumer_points_expiry_days: int = Field(default=365, ge=1, le=3660)
    consumer_points_order_cap: int = Field(default=1000, ge=1, le=100000)
    # Real WeChat Pay is fail-closed until every credential and a public HTTPS callback is configured.
    wechat_pay_enabled: bool = False
    wechat_shipping_enabled: bool = False
    carrier_tracking_url: str | None = None
    carrier_tracking_token: SecretStr | None = None
    shipping_auto_receipt_days: int = Field(default=0, ge=0, le=60)
    wechat_shop_credentials: SecretStr | None = None
    wechat_shop_pilot_test_consumer_ids: list[UUID] = Field(default_factory=list)
    affiliate_manual_payout_enabled: bool = False
    affiliate_sandbox_payout_enabled: bool = False
    affiliate_sandbox_channel_secret: SecretStr | None = None
    affiliate_sandbox_channel_url: str | None = None
    affiliate_wechat_payout_verify_enabled: bool = False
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
    # Dual-mode live streaming: local MediaMTX defaults; swap to cloud CDN URLs for production.
    live_rtmp_publish_base: str = "rtmp://127.0.0.1:1935/live"
    live_hls_public_base: str = "/live-hls/live"
    live_whip_public_base: str = "/live-rtc/live"
    live_media_webhook_secret: SecretStr | None = None
    # Object storage abstraction (local disk by default; switch to s3 for Aliyun OSS / Tencent COS / R2 / MinIO).
    media_storage_backend: Literal["local", "s3"] = "local"
    media_s3_endpoint: str | None = None
    media_s3_bucket: str | None = None
    media_s3_region: str = "auto"
    media_s3_access_key: str | None = None
    media_s3_secret_key: SecretStr | None = None
    media_s3_prefix: str = "media"
    media_s3_addressing_style: Literal["virtual", "path"] = "virtual"
    media_public_base_url: str | None = None
    # Hide Swagger/OpenAPI endpoints in production when enabled.
    disable_openapi_docs: bool = False

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def is_wallet_demo_topup_allowed(settings: Settings | None = None) -> bool:
    """Single source of truth shared by /storefront/features and POST /consumer/wallet/topup."""
    s = settings or get_settings()
    if s.app_env == "production" or s.wechat_pay_enabled:
        return False
    return bool(s.wallet_demo_topup_enabled)


def production_safety_violations(settings: Settings | None = None) -> list[str]:
    """Return all production safety redline violations (contains zero secret values)."""
    s = settings or get_settings()
    violations: list[str] = []
    if not s.private_membership_gate_enabled:
        violations.append("PRIVATE_MEMBERSHIP_GATE_ENABLED 必须显式设为 true")
    if s.consumer_dev_auth_enabled:
        violations.append("CONSUMER_DEV_AUTH_ENABLED 必须为 false")
    if s.wallet_demo_topup_enabled:
        violations.append("WALLET_DEMO_TOPUP_ENABLED 必须为 false")
    if s.social_gift_enabled:
        violations.append("SOCIAL_GIFT_ENABLED 必须为 false")
    if s.subscription_box_enabled:
        violations.append("SUBSCRIPTION_BOX_ENABLED 必须为 false")
    if s.affiliate_manual_payout_enabled:
        violations.append("AFFILIATE_MANUAL_PAYOUT_ENABLED 必须为 false")
    if s.affiliate_sandbox_payout_enabled:
        violations.append("AFFILIATE_SANDBOX_PAYOUT_ENABLED 必须为 false")
    if os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1":
        violations.append("XIANLINJI_PREPROD_SIMULATED 在生产环境不得为 1")
    return violations


def enforce_production_safety(settings: Settings | None = None) -> None:
    """Fail-closed startup guard for API and background workers in production / live-pay mode."""
    s = settings or get_settings()
    if s.app_env != "production" and not s.wechat_pay_enabled:
        return
    violations = production_safety_violations(s)
    if violations:
        raise RuntimeError(
            "生产安全配置校验未通过，拒绝启动：" + "；".join(violations)
        )
