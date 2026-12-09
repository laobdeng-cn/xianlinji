"""WeChat Mini Program subscribe message quota management and fail-closed delivery queue."""

import uuid
from datetime import datetime, timezone
from typing import Literal

import httpx
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.models.consumer_message import WechatSubscribeAuthorization, WechatSubscribeDelivery
from app.models.user import User

SubscribeScene = Literal["order_shipped", "refund_updated", "live_started"]
SUBSCRIBE_SCENES: tuple[SubscribeScene, ...] = ("order_shipped", "refund_updated", "live_started")
MAX_QUOTA = 100
MAX_DELIVERY_ATTEMPTS = 3
TOKEN_CACHE_PREFIX = "xianlinji:wechat:miniapp_token:"
TOKEN_CACHE_MAX_TTL = 6600
TOKEN_EXPIRED_ERRCODES = {40001, 42001}


def record_subscribe_grants(db: Session, user_id: uuid.UUID, grants: list[dict]) -> list[WechatSubscribeAuthorization]:
    now = datetime.now(timezone.utc)
    for item in grants:
        scene = item["scene"]
        template_id = item["template_id"]
        delta = 1 if item.get("accepted", True) else 0
        existing = db.scalar(
            select(WechatSubscribeAuthorization)
            .where(
                WechatSubscribeAuthorization.user_id == user_id,
                WechatSubscribeAuthorization.scene == scene,
                WechatSubscribeAuthorization.template_id == template_id,
            )
            .with_for_update()
        )
        if existing is None:
            db.add(WechatSubscribeAuthorization(
                user_id=user_id,
                scene=scene,
                template_id=template_id,
                remaining_count=delta,
                updated_at=now,
            ))
        else:
            existing.remaining_count = min(MAX_QUOTA, existing.remaining_count + delta)
            existing.updated_at = now
    db.flush()
    return list(db.scalars(
        select(WechatSubscribeAuthorization)
        .where(WechatSubscribeAuthorization.user_id == user_id)
        .order_by(WechatSubscribeAuthorization.scene, WechatSubscribeAuthorization.template_id)
    ).all())


def enqueue_subscribe_delivery(
    db: Session,
    *,
    user_id: uuid.UUID,
    scene: SubscribeScene,
    event_key: str,
    page: str,
    data: dict,
) -> bool:
    auth = db.scalar(
        select(WechatSubscribeAuthorization)
        .where(
            WechatSubscribeAuthorization.user_id == user_id,
            WechatSubscribeAuthorization.scene == scene,
            WechatSubscribeAuthorization.remaining_count > 0,
        )
        .order_by(WechatSubscribeAuthorization.updated_at.desc())
        .limit(1)
        .with_for_update()
    )
    if auth is None:
        return False
    result = db.execute(
        insert(WechatSubscribeDelivery)
        .values(
            id=uuid.uuid4(),
            event_key=event_key[:160],
            user_id=user_id,
            scene=scene,
            template_id=auth.template_id,
            page=page[:300],
            payload=data,
            status="queued",
        )
        .on_conflict_do_nothing(index_elements=[WechatSubscribeDelivery.event_key])
    )
    if result.rowcount:
        auth.remaining_count -= 1
        auth.updated_at = datetime.now(timezone.utc)
        return True
    return False


def _token_cache_key(appid: str) -> str:
    return f"{TOKEN_CACHE_PREFIX}{appid}"


def _invalidate_access_token(appid: str) -> None:
    try:
        redis_client.delete(_token_cache_key(appid))
    except RedisError:
        pass


def _fetch_access_token(appid: str, secret: str, *, force_refresh: bool = False) -> str:
    cache_key = _token_cache_key(appid)
    if not force_refresh:
        try:
            cached = redis_client.get(cache_key)
            if cached:
                return str(cached)
        except RedisError:
            pass

    response = httpx.get(
        "https://api.weixin.qq.com/cgi-bin/token",
        params={"grant_type": "client_credential", "appid": appid, "secret": secret},
        timeout=5.0,
    )
    response.raise_for_status()
    payload = response.json()
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not token:
        raise ValueError(f"wechat token error: {payload.get('errmsg', 'unknown') if isinstance(payload, dict) else 'invalid'}")
    token_str = str(token)
    raw_expires = payload.get("expires_in", 7200) if isinstance(payload, dict) else 7200
    try:
        ttl = max(60, min(int(raw_expires) - 300, TOKEN_CACHE_MAX_TTL))
    except (TypeError, ValueError):
        ttl = TOKEN_CACHE_MAX_TTL
    try:
        redis_client.set(cache_key, token_str, ex=ttl)
    except RedisError:
        pass
    return token_str


def _send_subscribe_request(access_token: str, *, openid: str, row: WechatSubscribeDelivery) -> dict:
    response = httpx.post(
        "https://api.weixin.qq.com/cgi-bin/message/subscribe/send",
        params={"access_token": access_token},
        json={
            "touser": openid,
            "template_id": row.template_id,
            "page": row.page.lstrip("/"),
            "data": row.payload,
        },
        timeout=5.0,
    )
    response.raise_for_status()
    body = response.json()
    return body if isinstance(body, dict) else {"errcode": -1, "errmsg": "invalid_response"}


def dispatch_pending_subscribe_deliveries(db: Session, *, limit: int = 50) -> dict[str, int]:
    rows = list(db.scalars(
        select(WechatSubscribeDelivery)
        .where(WechatSubscribeDelivery.status == "queued")
        .order_by(WechatSubscribeDelivery.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all())
    counts = {"processed": len(rows), "sent": 0, "retried": 0, "failed": 0, "skipped_unconfigured": 0}
    if not rows:
        return counts
    settings = get_settings()
    secret = settings.wechat_appsecret.get_secret_value() if settings.wechat_appsecret else ""
    configured = bool(settings.wechat_appid and secret)
    access_token: str | None = None
    if configured:
        try:
            access_token = _fetch_access_token(settings.wechat_appid, secret)
        except (httpx.HTTPError, ValueError) as exc:
            for row in rows:
                row.attempts += 1
                row.last_error = str(exc)[:300]
                if row.attempts >= MAX_DELIVERY_ATTEMPTS:
                    row.status = "failed"
                    counts["failed"] += 1
                else:
                    counts["retried"] += 1
            db.commit()
            return counts

    now = datetime.now(timezone.utc)
    for row in rows:
        row.attempts += 1
        user = db.get(User, row.user_id)
        openid = user.wechat_openid if user and user.is_active else None
        if not configured or not openid or openid.startswith(("dev:", "preview:")):
            row.status = "skipped_unconfigured"
            row.last_error = "wechat_credentials_or_openid_unavailable"
            counts["skipped_unconfigured"] += 1
            continue
        try:
            body = _send_subscribe_request(access_token or "", openid=openid, row=row)
            if body.get("errcode") in TOKEN_EXPIRED_ERRCODES and settings.wechat_appid:
                _invalidate_access_token(settings.wechat_appid)
                access_token = _fetch_access_token(settings.wechat_appid, secret, force_refresh=True)
                body = _send_subscribe_request(access_token, openid=openid, row=row)
            if body.get("errcode", 0) == 0:
                row.status = "sent"
                row.sent_at = now
                row.last_error = None
                counts["sent"] += 1
            else:
                row.status = "failed"
                row.last_error = str(body.get("errmsg", "wechat_send_rejected"))[:300]
                counts["failed"] += 1
        except (httpx.HTTPError, ValueError) as exc:
            row.last_error = str(exc)[:300]
            if row.attempts >= MAX_DELIVERY_ATTEMPTS:
                row.status = "failed"
                counts["failed"] += 1
            else:
                counts["retried"] += 1
    db.commit()
    return counts
