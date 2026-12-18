"""WeChat Mini Program subscribe message quota management and fail-closed delivery queue."""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.cache import redis_client
from app.core.config import get_settings
from app.models.consumer_message import WechatSubscribeAuthorization, WechatSubscribeDelivery
from app.models.user import User
from app.services.live_notifications import still_following_live

SubscribeScene = Literal["order_shipped", "refund_updated", "live_started"]
SUBSCRIBE_SCENES: tuple[SubscribeScene, ...] = ("order_shipped", "refund_updated", "live_started")
MAX_QUOTA = 100
MAX_DELIVERY_ATTEMPTS = 3
TOKEN_CACHE_PREFIX = "xianlinji:wechat:miniapp_token:"
TOKEN_CACHE_MAX_TTL = 6600
TOKEN_EXPIRED_ERRCODES = {40001, 42001}


def record_subscribe_grants(db: Session, user_id: uuid.UUID, grants: list[dict]) -> list[WechatSubscribeAuthorization]:
    now = datetime.now(timezone.utc)
    # A template can occur more than once in a single consent response.
    unique = {}
    for item in grants:
        key = (item["scene"], item["template_id"])
        unique[key] = unique.get(key, True) and item.get("accepted", True)
    for (scene, template_id), accepted in sorted(unique.items()):
        delta = int(accepted)
        db.execute(
            insert(WechatSubscribeAuthorization)
            .values(user_id=user_id, scene=scene, template_id=template_id, remaining_count=delta, updated_at=now)
            .on_conflict_do_update(
                constraint="uq_wx_subscribe_user_scene_tpl",
                set_={
                    "remaining_count": func.least(MAX_QUOTA, WechatSubscribeAuthorization.remaining_count + delta),
                    "updated_at": now,
                },
            )
        )
    return list(db.scalars(
        select(WechatSubscribeAuthorization)
        .where(WechatSubscribeAuthorization.user_id == user_id)
        .order_by(WechatSubscribeAuthorization.scene, WechatSubscribeAuthorization.template_id)
        .execution_options(populate_existing=True)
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
        .execution_options(populate_existing=True)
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
        # SessionLocal has autoflush disabled. Consume the locked grant now
        # so another event in the same transaction cannot reuse it.
        db.execute(
            update(WechatSubscribeAuthorization)
            .where(WechatSubscribeAuthorization.id == auth.id)
            .values(remaining_count=auth.remaining_count - 1, updated_at=datetime.now(timezone.utc))
        )
        return True
    return False


def _token_cache_key(appid: str) -> str:
    return f"{TOKEN_CACHE_PREFIX}{appid}"


def _invalidate_access_token(appid: str) -> None:
    try:
        redis_client.delete(_token_cache_key(appid))
    except RedisError:
        pass


class _WeChatLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # HTTPX logs query strings (including credentials) at INFO.
        return "api.weixin.qq.com/cgi-bin/" not in record.getMessage()


logging.getLogger("httpx").addFilter(_WeChatLogFilter())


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
    if not isinstance(token, str) or not token.strip():
        raise ValueError("invalid_wechat_token_response")
    token_str = token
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
    if not isinstance(body, dict) or type(body.get("errcode")) is not int:
        raise ValueError("invalid_wechat_send_response")
    return body


def _retry_or_fail(row: WechatSubscribeDelivery, reason: str) -> None:
    row.status = "failed" if row.attempts >= MAX_DELIVERY_ATTEMPTS else "queued"
    if row.status == "queued":
        row.retry_at = func.now() + timedelta(minutes=2 ** (row.attempts - 1))
    row.last_error = reason


def dispatch_pending_subscribe_deliveries(db: Session, *, limit: int = 50) -> dict[str, int]:
    counts = dict(processed=0, sent=0, retried=0, failed=0, skipped_unconfigured=0, unconfirmed=0)
    settings = get_settings()
    secret = settings.wechat_appsecret.get_secret_value() if settings.wechat_appsecret else ""
    access_token = None
    delivery = WechatSubscribeDelivery
    # Skip locks before applying the limit. Pin the due time for this pass so
    # even a very slow batch can't pick up its own retries.
    cutoff = db.scalar(select(func.clock_timestamp()))
    claim = (
        select(delivery)
        .where(delivery.status == "queued", or_(delivery.retry_at.is_(None), delivery.retry_at <= cutoff))
        .order_by(delivery.created_at, delivery.id)
        .with_for_update(skip_locked=True)
        .limit(1)
        .execution_options(populate_existing=True)
    )
    for _ in range(limit):
        row = db.scalar(claim)
        if row is None:
            break
        counts["processed"] += 1
        row.attempts += 1
        row.retry_at = None
        user = db.get(User, row.user_id)
        openid = user.wechat_openid if user and user.is_active else None
        if row.scene == "live_started" and not still_following_live(db, row):
            # Only queued rows are eligible here. No delivery has been attempted
            # successfully or ambiguously, so the grant can safely be returned.
            auth = WechatSubscribeAuthorization
            db.execute(update(auth).where(
                auth.user_id == row.user_id, auth.scene == row.scene, auth.template_id == row.template_id,
            ).values(remaining_count=func.least(MAX_QUOTA, auth.remaining_count + 1)))
            row.status = "failed"
            row.last_error = "live_notification_no_longer_applicable"
        elif not settings.wechat_appid or not secret or not openid or openid.startswith(("dev:", "preview:")):
            row.status = "skipped_unconfigured"
            row.last_error = "wechat_credentials_or_openid_unavailable"
        else:
            # Persist before external I/O. A crashed worker cannot silently resend.
            row.status = "unconfirmed"
            row.last_error = "wechat_delivery_unconfirmed"
            db.commit()
            for attempt in range(2):
                if not access_token:
                    try:
                        if attempt:
                            access_token = _fetch_access_token(settings.wechat_appid, secret, force_refresh=True)
                        else:
                            access_token = _fetch_access_token(settings.wechat_appid, secret)
                    except (httpx.HTTPError, ValueError):
                        _retry_or_fail(row, "wechat_token_unavailable")
                        break
                try:
                    body = _send_subscribe_request(access_token, openid=openid, row=row)
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                    _retry_or_fail(row, "wechat_connection_unavailable")
                    break
                except (httpx.HTTPError, ValueError):
                    # The provider may already have delivered this message.
                    break
                code = body["errcode"]
                if code in TOKEN_EXPIRED_ERRCODES:
                    _invalidate_access_token(settings.wechat_appid)
                    access_token = None
                    if not attempt:
                        continue
                    _retry_or_fail(row, "wechat_token_unavailable")
                    break
                if code == 0:
                    row.status = "sent"
                    row.sent_at = datetime.now(timezone.utc)
                    row.last_error = None
                else:
                    row.status = "failed"
                    row.last_error = f"wechat_send_rejected:{code}"[:300]
                break
        counts["retried" if row.status == "queued" else row.status] += 1
        # Token failures affect the whole app. Preserve unattempted messages.
        stop = row.last_error == "wechat_token_unavailable"
        db.commit()
        if stop:
            break
    return counts
