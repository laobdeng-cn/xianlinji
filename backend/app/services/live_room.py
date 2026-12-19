"""Dual-mode live streaming URLs, signed publish auth, and WebSocket room broker."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from typing import Any
from urllib.parse import parse_qs, urlencode
from uuid import UUID

from fastapi import WebSocket
from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.core.config import get_settings
from app.core.security import jwt_key
from app.models.coupon import CouponCampaign
from app.models.live import LiveComment, LiveSession
from app.models.product import Product
from app.schemas.catalog import ProductOut

STREAM_MODES = ("self_hosted", "cloud_cdn", "wechat_channels")
RoomSnapshot = Callable[[UUID], dict]

_BLOCKED_LIVE_WORDS = (
    "加微信转账",
    "私下转账",
    "加v转账",
    "刷单兼职",
    "网络赌博",
    "赌博平台",
    "代开发票",
    "色情网站",
    "外挂脚本",
)
_LOCAL_PLAY_LEASES: dict[str, float] = {}
_LOCAL_RATE_WINDOWS: dict[str, tuple[int, float]] = {}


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


def sign_stream_playback_token(stream_key: str, *, ttl_seconds: int = 7200) -> str:
    exp = int(time.time()) + max(60, ttl_seconds)
    digest = hmac.new(
        _signing_secret(),
        f"live-play:{stream_key}:{exp}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:24]
    return f"{exp}.{digest}"


def verify_stream_playback_token(stream_key: str, token: str | None) -> bool:
    if not stream_key or not token:
        return False
    parts = token.strip().split(".", 1)
    if len(parts) != 2:
        return False
    exp_str, sig = parts
    if not exp_str.isdigit():
        return False
    exp = int(exp_str)
    if exp < int(time.time()):
        return False
    expected = hmac.new(
        _signing_secret(),
        f"live-play:{stream_key}:{exp}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:24]
    return hmac.compare_digest(expected, sig)


def extract_query_param(query: str | None, name: str) -> str | None:
    if not query:
        return None
    parsed = parse_qs(query.lstrip("?"), keep_blank_values=False)
    values = parsed.get(name)
    return values[0].strip() if values else None


def extract_stream_key_from_path(path: str) -> str | None:
    cleaned = path.strip().strip("/")
    if not cleaned:
        return None
    parts = cleaned.split("/")
    # Accept either "live/<stream_key>" or bare "<stream_key>"
    key = parts[-1]
    return key if key else None


def extract_query_token(query: str | None) -> str | None:
    return extract_query_param(query, "token")


def _lease_key(stream_key: str, client_ip: str) -> str:
    return f"xianlinji:live:playlease:{stream_key}:{client_ip.strip() or 'local'}"


def grant_playback_lease(stream_key: str, client_ip: str, *, ttl_seconds: int = 180) -> None:
    key = _lease_key(stream_key, client_ip)
    _LOCAL_PLAY_LEASES[key] = time.time() + ttl_seconds
    try:
        live_room_broker._redis.set(key, "1", ex=ttl_seconds)
    except RedisError:
        pass


def has_playback_lease(stream_key: str, client_ip: str) -> bool:
    key = _lease_key(stream_key, client_ip)
    now = time.time()
    local_exp = _LOCAL_PLAY_LEASES.get(key)
    if local_exp is not None:
        if local_exp > now:
            return True
        _LOCAL_PLAY_LEASES.pop(key, None)
    try:
        return bool(live_room_broker._redis.exists(key))
    except RedisError:
        return False


def check_live_rate_limit(bucket: str, *, limit: int, window_seconds: int) -> bool:
    """Return True if allowed, False if rate limit exceeded."""
    key = f"xianlinji:live:rl:{bucket}"
    try:
        with live_room_broker._redis.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            count = int(pipe.execute()[0])
        return count <= limit
    except RedisError:
        now = time.time()
        count, exp = _LOCAL_RATE_WINDOWS.get(key, (0, 0.0))
        if now >= exp:
            count, exp = 1, now + window_seconds
        else:
            count += 1
        _LOCAL_RATE_WINDOWS[key] = (count, exp)
        return count <= limit


def contains_blocked_live_words(content: str) -> str | None:
    normalized = "".join((content or "").lower().split())
    for word in _BLOCKED_LIVE_WORDS:
        if word in normalized:
            return word
    return None


def _mask_buyer_name(raw: str | None) -> str:
    text = (raw or "").strip()
    if not text:
        return "邻里成员"
    if len(text) == 1:
        return f"{text}*"
    return f"{text[0]}{'*' * min(2, len(text) - 1)}"


def broadcast_live_order_tickers(db, order) -> None:
    """Emit real-time purchase ticker banners for any live-attributed items in a newly placed order."""
    from sqlalchemy import select
    from app.models.order import MerchantOrder, OrderItem
    from app.models.user import User

    rows = db.execute(
        select(OrderItem.live_session_id, OrderItem.product_name_snapshot, OrderItem.quantity)
        .join(MerchantOrder, OrderItem.merchant_order_id == MerchantOrder.id)
        .where(
            MerchantOrder.consumer_order_id == order.id,
            OrderItem.live_session_id.is_not(None),
        )
    ).all()
    if not rows:
        return
    user = db.get(User, order.user_id)
    buyer_raw = (user.nickname if user and user.nickname else None) or order.recipient_name
    buyer_masked = _mask_buyer_name(buyer_raw)
    for session_id, product_name, quantity in rows:
        if session_id is None:
            continue
        live_room_broker.publish_sync(
            session_id,
            {
                "type": "order_ticker",
                "session_id": str(session_id),
                "buyer_name": buyer_masked,
                "product_name": product_name,
                "quantity": int(quantity),
            },
        )


def resolve_hls_url(row: LiveSession, *, play_token: str | None = None) -> str | None:
    if row.stream_mode == "cloud_cdn":
        return row.playback_hls_url
    if row.stream_mode == "self_hosted":
        if row.playback_hls_url:
            base_url = row.playback_hls_url
        elif row.stream_key:
            base = get_settings().live_hls_public_base.rstrip("/")
            base_url = f"{base}/{row.stream_key}/index.m3u8"
        else:
            return None
        if play_token and "pt=" not in base_url:
            sep = "&" if "?" in base_url else "?"
            return f"{base_url}{sep}{urlencode({'pt': play_token})}"
        return base_url
    return row.playback_hls_url


def playback_descriptor(row: LiveSession, *, include_play_token: bool = False) -> dict[str, Any]:
    pt: str | None = None
    if include_play_token and row.stream_mode == "self_hosted" and row.stream_key:
        pt = sign_stream_playback_token(row.stream_key)
    return {
        "mode": row.stream_mode,
        "stream_online": bool(row.stream_online),
        "hls_url": resolve_hls_url(row, play_token=pt),
        "flv_url": row.playback_flv_url,
        "play_token": pt,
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
    """One Redis subscription per serving worker, with local fallback."""

    HEARTBEAT = 10
    LEASE = 35

    def __init__(self, redis_url: str | None = None) -> None:
        self._url = redis_url or get_settings().redis_url
        self._redis = Redis.from_url(
            self._url, decode_responses=True, socket_timeout=0.4, socket_connect_timeout=0.4,
            retry=Retry(NoBackoff(), 0),
        )
        # Redis Pub/Sub ignores the selected logical database.
        db = self._redis.connection_pool.connection_kwargs.get("db", 0)
        self._channel = f"xianlinji:{get_settings().postgres_db}:{db}:live"
        self._rooms: dict[str, dict[WebSocket, asyncio.Queue[str]]] = defaultdict(dict)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._listener: asyncio.Task | None = None
        self._heartbeat: asyncio.Task | None = None
        self._worker = ""
        self._counts: dict[str, int] = {}

    def viewer_counts(self, ids: list[UUID]) -> dict[UUID, int]:
        if not ids:
            return {}
        try:
            with self._redis.pipeline(transaction=False) as pipe:
                for key in ids:
                    pipe.hvals(f"{self._channel}:{key}")
                return {key: sum(map(int, values)) for key, values in zip(ids, pipe.execute())}
        except (RedisError, ValueError):
            return {key: len(self._rooms.get(str(key), ())) for key in ids}

    def viewer_count(self, session_id: UUID) -> int:
        return self.viewer_counts([session_id])[session_id]

    def _presence(self, sizes: dict[str, int]) -> dict[str, int]:
        # Redis 8 field leases let dead workers disappear independently.
        try:
            with self._redis.pipeline() as pipe:
                for room, count in sizes.items():
                    name = f"{self._channel}:{room}"
                    if count:
                        pipe.hsetex(name, self._worker, count, ex=self.LEASE)
                    else:
                        pipe.hdel(name, self._worker)
                    pipe.hvals(name)
                values = pipe.execute()[1::2]
                return {room: sum(map(int, counts)) for room, counts in zip(sizes, values)}
        except (RedisError, ValueError):
            return sizes

    async def _request_reconnect(self, ws: WebSocket) -> None:
        with suppress(RuntimeError, OSError, asyncio.TimeoutError):
            await asyncio.wait_for(ws.close(code=1013), 2)

    def _send_local(self, room: str, message: str, exclude: WebSocket | None = None) -> None:
        for ws, queue in list(self._rooms.get(room, {}).items()):
            if ws is exclude:
                continue
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                # Force a fresh snapshot on reconnect instead of unbounded buffering.
                self._rooms[room].pop(ws, None)
                asyncio.create_task(self._request_reconnect(ws))

    def _publish(self, room: str, message: str) -> None:
        try:
            self._redis.publish(self._channel, json.dumps([self._worker, room, message], ensure_ascii=False))
        except RedisError:
            logging.getLogger(__name__).warning("Live event limited to local viewers: Redis unavailable")

    def publish_sync(self, session_id: UUID | str, payload: dict[str, Any]) -> None:
        room = str(session_id)
        message = json.dumps(payload, ensure_ascii=False, default=str)
        loop = self._loop
        if loop is not None and loop.is_running():
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(self._send_local, room, message)
        # An HTTP worker may have no local viewers at all.
        self._publish(room, message)

    async def _resync(self, snapshot: RoomSnapshot) -> None:
        # Pub/Sub does not replay lost frames. Rebuild once per room, never
        # once per viewer. The public loader also rechecks visibility.
        await self._refresh()
        for room, group in list(self._rooms.items()):
            try:
                state = await asyncio.to_thread(snapshot, UUID(room))
                message = json.dumps({"type": "init", "state": state}, ensure_ascii=False, default=str)
            except Exception:
                logging.getLogger(__name__).warning("Live snapshot unavailable after Redis recovery")
                for ws in list(group):
                    asyncio.create_task(self._request_reconnect(ws))
                continue
            if self._rooms.get(room) is group:
                self._send_local(room, message)

    async def _listen(self, snapshot: RoomSnapshot | None) -> None:
        while True:
            try:
                async with AsyncRedis.from_url(self._url, decode_responses=True, socket_connect_timeout=0.5) as client:
                    async with client.pubsub() as pub:
                        await pub.subscribe(self._channel)
                        async for event in pub.listen():
                            if event["type"] == "subscribe":
                                if self._ready.is_set() and snapshot is not None:
                                    await self._resync(snapshot)
                                self._ready.set()
                            elif event["type"] == "message":
                                try:
                                    origin, room, message = json.loads(event["data"])
                                    if origin != self._worker and room in self._rooms:
                                        self._send_local(room, message)
                                except (ValueError, TypeError):
                                    continue
            except (RedisError, OSError):
                self._ready.set()
                await asyncio.sleep(1)

    async def _refresh(self, room: str | None = None, exclude: WebSocket | None = None) -> int:
        async with self._lock:
            sizes = ({room: len(self._rooms.get(room, ()))} if room is not None else
                     {key: len(group) for key, group in self._rooms.items()})
            counts = await asyncio.to_thread(self._presence, sizes)
            for key, count in counts.items():
                if room is not None or self._counts.get(key) != count:
                    message = json.dumps({"type": "viewer_count", "viewer_count": count})
                    self._send_local(key, message, exclude)
                    await asyncio.to_thread(self._publish, key, message)
                if sizes[key]:
                    self._counts[key] = count
                else:
                    self._counts.pop(key, None)
            return counts.get(room, 0)

    async def _renew(self) -> None:
        while True:
            await asyncio.sleep(self.HEARTBEAT)
            await self._refresh()

    async def connect(self, session_id: UUID, ws: WebSocket, *,
                      snapshot: RoomSnapshot | None = None) -> tuple[int, asyncio.Queue[str]]:
        await ws.accept()
        if self._listener is None or self._listener.done():
            self._loop = asyncio.get_running_loop()
            self._worker = secrets.token_hex(16)
            self._ready = asyncio.Event()
            self._lock = asyncio.Lock()
            self._listener = asyncio.create_task(self._listen(snapshot))
            self._heartbeat = asyncio.create_task(self._renew())
        room = str(session_id)
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=128)
        self._rooms[room][ws] = queue
        try:
            await asyncio.wait_for(self._ready.wait(), 0.8)
        except asyncio.TimeoutError:
            self._ready.set()  # Local-only until the first successful subscribe.
        return await self._refresh(room, exclude=ws), queue

    async def disconnect(self, session_id: UUID, ws: WebSocket) -> None:
        room = str(session_id)
        if room not in self._rooms:
            return
        self._rooms[room].pop(ws, None)
        if not self._rooms[room]:
            self._rooms.pop(room)
        await self._refresh(room)
        if not self._rooms and self._listener:
            tasks = (self._listener, self._heartbeat)
            self._listener = self._heartbeat = self._loop = None
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


live_room_broker = LiveRoomBroker()
