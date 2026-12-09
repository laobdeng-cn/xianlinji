"""Helpers for consumer session tracking and account security audit logs."""

import ipaddress
import uuid
from datetime import datetime, timezone

import jwt
from fastapi import Request
from sqlalchemy.orm import Session

from app.core.security import jwt_key
from app.models.consumer_access import ConsumerSecurityEvent, ConsumerSession
from app.models.user import User


def mask_ip(request: Request | None) -> str | None:
    if request is None or request.client is None or not request.client.host:
        return None
    raw = request.client.host.strip()
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:32]
    if isinstance(addr, ipaddress.IPv4Address):
        parts = raw.split(".")
        return f"{parts[0]}.{parts[1]}.*.*"
    return ":".join(addr.exploded.split(":")[:3]) + ":*"


def infer_device_label(request: Request | None, provider: str) -> str:
    if request is not None:
        ua = (request.headers.get("user-agent") or "").strip()
        if "MicroMessenger" in ua:
            return "微信客户端 / 小程序"
        if "iPhone" in ua or "iOS" in ua:
            return "iOS 移动浏览器"
        if "Android" in ua:
            return "Android 移动浏览器"
        if ua:
            return ua[:60]
    return {
        "wechat": "微信小程序",
        "phone": "手机号快捷登录",
        "dev": "本地调试会话",
        "preview": "预览体验会话",
    }.get(provider, "消费者设备")


def record_security_event(
    db: Session,
    user_id: uuid.UUID,
    event_type: str,
    detail: str,
    request: Request | None = None,
) -> ConsumerSecurityEvent:
    row = ConsumerSecurityEvent(
        user_id=user_id,
        event_type=event_type[:32],
        detail=detail[:200],
        ip_hint=mask_ip(request),
    )
    db.add(row)
    return row


def record_issued_session(
    db: Session,
    user: User,
    token: str,
    provider: str,
    request: Request | None = None,
    *,
    event_type: str | None = None,
    event_detail: str | None = None,
) -> ConsumerSession:
    claims = jwt.decode(token, jwt_key(), algorithms=["HS256"], options={"verify_aud": False, "verify_iss": False})
    token_id = uuid.UUID(claims["jti"])
    expires_at = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    ip_hint = mask_ip(request)
    session = ConsumerSession(
        token_id=token_id,
        user_id=user.id,
        provider=provider,
        device_label=infer_device_label(request, provider),
        ip_hint=ip_hint,
        session_version=user.consumer_session_version,
        expires_at=expires_at,
    )
    db.add(session)
    if event_type:
        db.add(ConsumerSecurityEvent(
            user_id=user.id,
            event_type=event_type[:32],
            detail=(event_detail or f"通过 {provider} 登录账号")[:200],
            ip_hint=ip_hint,
        ))
    return session
