"""Dual-mode live streaming URLs, signed publish auth, and WebSocket room broker."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
from collections import defaultdict
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import WebSocket

from app.core.config import get_settings
from app.core.security import jwt_key
from app.models.coupon import CouponCampaign
from app.models.live import LiveComment, LiveSession
from app.models.product import Product
from app.schemas.catalog import ProductOut

STREAM_MODES = ("self_hosted", "cloud_cdn", "wechat_channels")


def generate_stream_key() -> str:
    return secrets.token_hex(12)


def ensure_stream_key(row: LiveSession) -> str:
    if not row.stream_key:
        row.stream_key = generate_stream_key()
    return row.stream_key


def _signing_secret() -> bytes:
    settings = get_settings()
    if settings.live_media_webhook_secret is not None:
        raw = settings.live_media_webhook_secret.get_secret_value()
        if raw:
            return raw.encode("utf-8")
    return jwt_key().encode("utf-8")


def sign_stream_publish_token(stream_key: str) -> str:
    digest = hmac.new(_signing_secret(), f"live-publish:{stream_key}".encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:32]


def verify_stream_publish_token(stream_key: str, token: str | None) -> bool:
    if not stream_key or not token:
        return False
    expected = sign_stream_publish_token(stream_key)
    return hmac.compare_digest(expected, token.strip())


def extract_stream_key_from_path(path: str) -> str | None:
    cleaned = path.strip().strip("/")
    if not cleaned:
        return None
    parts = cleaned.split("/")
    # Accept either "live/<stream_key>" or bare "<stream_key>"
    key = parts[-1]
    return key if key else None


def extract_query_token(query: str | None) -> str | None:
    if not query:
        return None
    parsed = parse_qs(query.lstrip("?"), keep_blank_values=False)
    values = parsed.get("token")
    return values[0].strip() if values else None


def resolve_hls_url(row: LiveSession) -> str | None:
    if row.stream_mode == "cloud_cdn":
        return row.playback_hls_url
    if row.stream_mode == "self_hosted":
        if row.playback_hls_url:
            return row.playback_hls_url
        if not row.stream_key:
            return None
        base = get_settings().live_hls_public_base.rstrip("/")
        return f"{base}/{row.stream_key}/index.m3u8"
    return row.playback_hls_url


def playback_descriptor(row: LiveSession) -> dict[str, Any]:
    return {
        "mode": row.stream_mode,
        "stream_online": bool(row.stream_online),
        "hls_url": resolve_hls_url(row),
        "flv_url": row.playback_flv_url,
    }


def merchant_stream_config(row: LiveSession) -> dict[str, Any]:
    settings = get_settings()
    key = ensure_stream_key(row)
    token = sign_stream_publish_token(key)
    rtmp_base = settings.live_rtmp_publish_base.rstrip("/")
    whip_base = settings.live_whip_public_base.rstrip("/")
    return {
        "session_id": str(row.id),
        "stream_mode": row.stream_mode,
        "stream_key": key,
        "publish_token": token,
        "rtmp_server": rtmp_base,
        "rtmp_stream_key": f"{key}?token={token}",
        "rtmp_url": f"{rtmp_base}/{key}?token={token}",
        "whip_url": f"{whip_base}/{key}/whip?token={token}",
        "hls_url": resolve_hls_url(row),
        "playback_hls_url": row.playback_hls_url,
        "playback_flv_url": row.playback_flv_url,
        "stream_online": bool(row.stream_online),
    }


def serialize_comment(row: LiveComment) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "session_id": str(row.session_id),
        "user_id": str(row.user_id) if row.user_id else None,
        "sender_role": row.sender_role,
        "sender_name": row.sender_name,
        "content": row.content,
        "is_pinned": bool(row.is_pinned),
        "created_at": row.created_at.isoformat(),
    }


def serialize_coupon(campaign: CouponCampaign | None) -> dict[str, Any] | None:
    if campaign is None:
        return None
    return {
        "id": str(campaign.id),
        "title": campaign.title,
        "coupon_kind": campaign.coupon_kind,
        "scope_type": campaign.scope_type,
        "store_id": str(campaign.store_id) if campaign.store_id else None,
        "minimum_cents": campaign.minimum_cents,
        "discount_cents": campaign.discount_cents,
        "discount_bps": campaign.discount_bps,
        "max_discount_cents": campaign.max_discount_cents,
        "starts_at": campaign.starts_at.isoformat(),
        "ends_at": campaign.ends_at.isoformat(),
    }


def serialize_featured_product(product: Product | None) -> dict[str, Any] | None:
    if product is None:
        return None
    return ProductOut.model_validate(product).model_dump(mode="json")


class LiveRoomBroker:
    """In-process WebSocket fan-out broker with sync-route bridge."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    def viewer_count(self, session_id: UUID | str) -> int:
        return len(self._rooms.get(str(session_id), ()))

    async def connect(self, session_id: UUID | str, ws: WebSocket) -> int:
        self._loop = asyncio.get_running_loop()
        key = str(session_id)
        await ws.accept()
        self._rooms[key].add(ws)
        return len(self._rooms[key])

    async def broadcast_viewer_count(self, session_id: UUID | str, *, exclude: WebSocket | None = None) -> None:
        key = str(session_id)
        sockets = [s for s in self._rooms.get(key, ()) if s is not exclude]
        if not sockets:
            return
        message = json.dumps({"type": "viewer_count", "viewer_count": self.viewer_count(key)}, ensure_ascii=False)
        for ws in sockets:
            try:
                await ws.send_text(message)
            except Exception:
                self._rooms.get(key, set()).discard(ws)

    async def disconnect(self, session_id: UUID | str, ws: WebSocket) -> int:
        key = str(session_id)
        sockets = self._rooms.get(key)
        if sockets is not None:
            sockets.discard(ws)
            if not sockets:
                self._rooms.pop(key, None)
        count = self.viewer_count(key)
        if count > 0:
            await self.broadcast(key, {"type": "viewer_count", "viewer_count": count})
        return count

    async def broadcast(self, session_id: UUID | str, payload: dict[str, Any]) -> None:
        key = str(session_id)
        sockets = list(self._rooms.get(key, ()))
        if not sockets:
            return
        message = json.dumps(payload, ensure_ascii=False, default=str)
        stale: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        if stale:
            current = self._rooms.get(key)
            if current is not None:
                for ws in stale:
                    current.discard(ws)
                if not current:
                    self._rooms.pop(key, None)

    def publish_sync(self, session_id: UUID | str, payload: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if not self._rooms.get(str(session_id)):
            return
        try:
            loop.call_soon_threadsafe(lambda: asyncio.create_task(self.broadcast(session_id, payload)))
        except RuntimeError:
            pass


live_room_broker = LiveRoomBroker()
