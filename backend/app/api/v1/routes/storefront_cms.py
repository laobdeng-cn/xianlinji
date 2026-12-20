"""Storefront Home CMS (banners, hot searches, club notice) and production launch readiness checks."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import object_storage, product_images
from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.security import get_current_platform_admin
from app.db.session import engine, get_db
from app.models.storefront_cms import StorefrontBanner, StorefrontConfig
from app.models.user import User

router = APIRouter(tags=["首页运营与上线自检"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(get_current_platform_admin)]

LinkType = Literal["category", "product", "live", "membership", "none"]
HOT_SEARCHES_KEY = "home_hot_searches"
CLUB_BANNER_KEY = "home_club_banner"

DEFAULT_HOT_SEARCHES = ["嫩甜玉米", "现摘小白菜", "贡耕礼盒", "有机草莓"]
DEFAULT_CLUB_BANNER = "凭邀请码立即开通 · 解锁直播与下单，赠积分与无门槛礼券"


class BannerCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kicker: str = Field(default="时令鲜采", min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=60)
    headline: str = Field(default="", max_length=80)
    caption: str = Field(default="", max_length=160)
    image_url: str | None = Field(default=None, max_length=500)
    link_type: LinkType = "category"
    link_target: str = Field(default="", max_length=120)
    sort_order: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class BannerUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kicker: str | None = Field(default=None, min_length=1, max_length=32)
    title: str | None = Field(default=None, min_length=1, max_length=60)
    headline: str | None = Field(default=None, max_length=80)
    caption: str | None = Field(default=None, max_length=160)
    image_url: str | None = Field(default=None, max_length=500)
    link_type: LinkType | None = None
    link_target: str | None = Field(default=None, max_length=120)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None


class StorefrontSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hot_searches: list[str] = Field(default_factory=list, max_length=12)
    club_banner_copy: str = Field(default=DEFAULT_CLUB_BANNER, min_length=2, max_length=120)


def _serialize_banner(row: StorefrontBanner) -> dict:
    resolved_image = row.image_url
    if row.image_storage_key:
        cdn = object_storage.public_cdn_url(row.image_storage_key)
        resolved_image = cdn or f"/api/v1/storefront/banners/{row.id}/image?v={row.image_storage_key.removesuffix('.webp')}"
    return {
        "id": str(row.id),
        "kicker": row.kicker,
        "title": row.title,
        "headline": row.headline,
        "caption": row.caption,
        "image_url": resolved_image,
        "has_uploaded_image": bool(row.image_storage_key),
        "link_type": row.link_type,
        "link_target": row.link_target,
        "sort_order": row.sort_order,
        "is_active": row.is_active,
        "updated_at": row.updated_at,
    }


def _read_settings(db: Session) -> dict:
    hot_row = db.get(StorefrontConfig, HOT_SEARCHES_KEY)
    club_row = db.get(StorefrontConfig, CLUB_BANNER_KEY)
    hot_list = hot_row.value if (hot_row and isinstance(hot_row.value, list)) else DEFAULT_HOT_SEARCHES
    hot_clean = [str(item).strip() for item in hot_list if str(item).strip()][:12]
    club_copy = (
        club_row.value.get("copy", DEFAULT_CLUB_BANNER)
        if (club_row and isinstance(club_row.value, dict))
        else DEFAULT_CLUB_BANNER
    )
    return {
        "hot_searches": hot_clean or DEFAULT_HOT_SEARCHES,
        "club_banner_copy": str(club_copy).strip() or DEFAULT_CLUB_BANNER,
    }


def _public_feature_flags() -> dict:
    s = get_settings()
    return {
        "private_membership_gate_enabled": bool(s.private_membership_gate_enabled),
        "wallet_topup_enabled": bool(s.wallet_demo_topup_enabled),
        "social_gift_enabled": bool(s.social_gift_enabled),
        "subscription_box_enabled": bool(s.subscription_box_enabled),
    }


@router.get("/storefront/features")
def public_feature_flags(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _public_feature_flags()


@router.get("/storefront/home-config")
def public_home_config(db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(StorefrontBanner)
        .where(StorefrontBanner.is_active.is_(True))
        .order_by(StorefrontBanner.sort_order, StorefrontBanner.created_at)
        .limit(10)
    ).all()
    cfg = _read_settings(db)
    flags = _public_feature_flags()
    return {
        "banners": [_serialize_banner(r) for r in rows],
        "hot_searches": cfg["hot_searches"],
        "club_banner_copy": cfg["club_banner_copy"],
        "private_gate_enabled": flags["private_membership_gate_enabled"],
        "features": flags,
    }


@router.get("/storefront/banners/{banner_id}/image")
def public_banner_image(banner_id: UUID, db: Db):
    row = db.get(StorefrontBanner, banner_id)
    if row is None or not row.image_storage_key:
        raise HTTPException(404, "活动头图不存在")
    return product_images.jpeg_preview_response(row.image_storage_key)


@router.get("/platform/storefront/banners")
def platform_list_banners(db: Db, _admin: Admin):
    rows = db.scalars(
        select(StorefrontBanner).order_by(StorefrontBanner.sort_order, StorefrontBanner.created_at)
    ).all()
    return {"items": [_serialize_banner(r) for r in rows]}


@router.post("/platform/storefront/banners", status_code=201)
def platform_create_banner(payload: BannerCreateIn, db: Db, _admin: Admin):
    row = StorefrontBanner(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_banner(row)


@router.patch("/platform/storefront/banners/{banner_id}")
def platform_update_banner(banner_id: UUID, payload: BannerUpdateIn, db: Db, _admin: Admin):
    row = db.scalar(select(StorefrontBanner).where(StorefrontBanner.id == banner_id).with_for_update())
    if row is None:
        raise HTTPException(404, "首页活动 Banner 不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _serialize_banner(row)


@router.put("/platform/storefront/banners/{banner_id}/image")
def platform_upload_banner_image(banner_id: UUID, db: Db, _admin: Admin, file: UploadFile = File(...)):
    row = db.scalar(select(StorefrontBanner).where(StorefrontBanner.id == banner_id).with_for_update())
    if row is None:
        raise HTTPException(404, "首页活动 Banner 不存在")
    previous = row.image_storage_key
    key = product_images.save_product_image(file)
    row.image_storage_key = key
    row.image_url = f"/api/v1/storefront/banners/{row.id}/image?v={key.removesuffix('.webp')}"
    try:
        db.commit()
    except Exception:
        db.rollback()
        product_images.discard_image(key)
        raise
    if previous:
        product_images.discard_image(previous)
    db.refresh(row)
    return _serialize_banner(row)


@router.delete("/platform/storefront/banners/{banner_id}", status_code=204)
def platform_delete_banner(banner_id: UUID, db: Db, _admin: Admin):
    row = db.scalar(select(StorefrontBanner).where(StorefrontBanner.id == banner_id).with_for_update())
    if row is None:
        raise HTTPException(404, "首页活动 Banner 不存在")
    previous = row.image_storage_key
    db.delete(row)
    db.commit()
    if previous:
        product_images.discard_image(previous)


@router.get("/platform/storefront/settings")
def platform_get_settings(db: Db, _admin: Admin):
    return _read_settings(db)


@router.put("/platform/storefront/settings")
def platform_save_settings(payload: StorefrontSettingsIn, db: Db, _admin: Admin):
    hot = [item.strip() for item in payload.hot_searches if item.strip()][:12]
    copy = payload.club_banner_copy.strip() or DEFAULT_CLUB_BANNER
    now = datetime.now(timezone.utc)
    for key, val in ((HOT_SEARCHES_KEY, hot), (CLUB_BANNER_KEY, {"copy": copy})):
        existing = db.get(StorefrontConfig, key)
        if existing is None:
            db.add(StorefrontConfig(key=key, value=val, updated_at=now))
        else:
            existing.value = val
            existing.updated_at = now
    db.commit()
    return _read_settings(db)


@router.get("/platform/readiness")
def platform_production_readiness(_admin: Admin):
    """Real-time production launch checklist covering storage, payment, auth, SMS, logistics, and private gate."""
    s = get_settings()

    pg_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        pg_ok = True
    except SQLAlchemyError:
        pass

    redis_ok = False
    try:
        redis_ok = bool(redis_client.ping())
    except RedisError:
        pass

    storage = object_storage.s3_configured_summary()
    wechat_auth_ready = bool(s.wechat_appid and s.wechat_appsecret and s.wechat_appsecret.get_secret_value())
    wechat_pay_ready = bool(
        s.wechat_pay_enabled
        and s.wechat_pay_mchid
        and s.wechat_pay_merchant_serial
        and s.wechat_pay_private_key_path
        and s.wechat_pay_apiv3_key
        and s.wechat_pay_notify_url
    )
    sms_ready = bool(s.consumer_sms_gateway_url and s.consumer_sms_gateway_token and s.consumer_sms_gateway_token.get_secret_value())
    carrier_ready = bool(s.carrier_tracking_url and s.carrier_tracking_token and s.carrier_tracking_token.get_secret_value())
    live_cdn_ready = not s.live_hls_public_base.startswith("/") or bool(s.live_media_webhook_secret)

    checks = [
        {
            "key": "database_redis",
            "title": "PostgreSQL 与 Redis 核心存储",
            "status": "ready" if (pg_ok and redis_ok) else "blocked",
            "detail": f"PostgreSQL: {'正常' if pg_ok else '异常'} · Redis: {'正常' if redis_ok else '异常'}",
            "action": "确保数据库与缓存服务健康运行",
        },
        {
            "key": "private_membership_gate",
            "title": "私域会员推荐邀请制门禁",
            "status": "ready" if s.private_membership_gate_enabled else "blocked",
            "detail": (
                f"已开启（默认名额 {s.private_invite_default_quota} · 新人 {s.private_invite_welcome_points} 积分 · 推荐人 {s.private_invite_inviter_points} 积分）"
                if s.private_membership_gate_enabled
                else "当前未开启，未激活访客可直接下单与看播（生产上线前必须开启）"
            ),
            "action": "生产环境保持 PRIVATE_MEMBERSHIP_GATE_ENABLED=true",
        },
        {
            "key": "production_safety_flags",
            "title": "生产环境测试/演示开关关闭核查",
            "status": (
                "blocked"
                if (
                    s.consumer_dev_auth_enabled
                    or s.wallet_demo_topup_enabled
                    or s.social_gift_enabled
                    or os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1"
                )
                else "ready"
            ),
            "detail": (
                "检测到未关闭的测试或演示开关："
                + "、".join(
                    label
                    for flag, label in (
                        (s.consumer_dev_auth_enabled, "CONSUMER_DEV_AUTH_ENABLED"),
                        (s.wallet_demo_topup_enabled, "WALLET_DEMO_TOPUP_ENABLED"),
                        (s.social_gift_enabled, "SOCIAL_GIFT_ENABLED"),
                        (os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1", "XIANLINJI_PREPROD_SIMULATED"),
                    )
                    if flag
                )
                if (
                    s.consumer_dev_auth_enabled
                    or s.wallet_demo_topup_enabled
                    or s.social_gift_enabled
                    or os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1"
                )
                else "开发登录、演示充值、未接入实付的社交赠礼及预发布模拟开关均已安全关闭"
            ),
            "action": "生产环境确保上述测试/演示环境变量全部关闭",
        },
        {
            "key": "object_storage",
            "title": "云对象存储（OSS / COS / R2 + CDN）",
            "status": "ready" if storage["s3_active"] else ("blocked" if storage["backend"] == "s3" else "warn"),
            "detail": (
                f"已接入 S3 兼容存储（Bucket: {storage['bucket']}，CDN: {storage['cdn_base_url'] or '直出'}）"
                if storage["s3_active"]
                else (
                    f"已选 S3 但缺少配置：{', '.join(storage['missing'])}"
                    if storage["backend"] == "s3"
                    else "当前使用本地磁盘存储（适合本地/演示，上线前建议切 MEDIA_STORAGE_BACKEND=s3）"
                )
            ),
            "action": "配置 MEDIA_STORAGE_BACKEND=s3 与 OSS/COS 密钥及 CDN 域名",
        },
        {
            "key": "wechat_miniapp_auth",
            "title": "微信小程序正式登录（AppID / Secret）",
            "status": "ready" if wechat_auth_ready else "warn",
            "detail": "已配置正式 AppID 与 AppSecret" if wechat_auth_ready else "未配置正式微信 AppID/Secret（当前仅限本地测试口令登录）",
            "action": "在 backend/.env 与 manifest.json 填入正式小程序凭据并关闭测试登录开关",
        },
        {
            "key": "wechat_pay_v3",
            "title": "微信支付 v3 与公网 HTTPS 回调",
            "status": "ready" if wechat_pay_ready else "warn",
            "detail": "微信支付 v3 已就绪" if wechat_pay_ready else "默认 Fail-Closed 未开启，需补齐商户号、证书私钥与公网 HTTPS notify_url",
            "action": "配置 WECHAT_PAY_ENABLED=true 及全套 v3 商户证书",
        },
        {
            "key": "sms_gateway",
            "title": "短信验证码网关",
            "status": "ready" if sms_ready else "warn",
            "detail": "已配置短信网关" if sms_ready else "未配置 CONSUMER_SMS_GATEWAY_URL（手机号换绑/登录将自动提示暂未开通）",
            "action": "填入短信适配器 HTTPS 地址与 Bearer Token",
        },
        {
            "key": "carrier_tracking",
            "title": "全国冷链物流轨迹查询",
            "status": "ready" if carrier_ready else "warn",
            "detail": "已配置承运商轨迹查询适配器" if carrier_ready else "未配置 CARRIER_TRACKING_URL（默认使用商家手工发货记录兜底）",
            "action": "配置快递100/顺丰适配网关实现自动物流轨迹同步",
        },
        {
            "key": "live_streaming",
            "title": "双模式直播推拉流",
            "status": "ready" if live_cdn_ready else "warn",
            "detail": f"当前 HLS 入口：{s.live_hls_public_base}（演示走 MediaMTX；正式上线可零代码切换云直播 CDN 或视频号）",
            "action": "正式放量时将场次切换为 cloud_cdn 或 wechat_channels 模式",
        },
    ]

    ready_count = sum(1 for c in checks if c["status"] == "ready")
    blocked_count = sum(1 for c in checks if c["status"] == "blocked")
    return {
        "checked_at": datetime.now(timezone.utc),
        "ready_count": ready_count,
        "total_count": len(checks),
        "blocked_count": blocked_count,
        "storage": storage,
        "checks": checks,
    }
