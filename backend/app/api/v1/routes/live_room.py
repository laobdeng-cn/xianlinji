"""Real-time live room WebSocket, comments, likes, host studio controls, and MediaMTX webhooks."""

from __future__ import annotations

import asyncio
import hmac
import os
import jwt
from jwt import InvalidTokenError
from typing import Annotated, Literal
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer, get_optional_consumer, resolve_consumer_from_token_str
from app.core.security import (
    MerchantIdentity,
    PLATFORM_AUDIENCE,
    TOKEN_AUDIENCE,
    TOKEN_ISSUER,
    get_current_merchant,
    jwt_key,
    require_merchant_roles,
)
from app.db.session import SessionLocal, get_db
from app.models.coupon import CouponCampaign
from app.models.live import LiveComment, LiveRoomMute, LiveSession
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services.catalog import public_store_conditions
from app.services.live import PUBLIC_STATUSES, active_live_coupon, available_live_coupons, public_session_products, session_metrics, utc_now
from app.services.live_room import (
    check_live_rate_limit,
    contains_blocked_live_words,
    ensure_stream_key,
    extract_query_param,
    extract_query_token,
    extract_stream_key_from_path,
    generate_stream_key,
    grant_playback_lease,
    has_playback_lease,
    live_room_broker,
    merchant_stream_config,
    playback_descriptor,
    serialize_comment,
    serialize_coupon,
    serialize_featured_product,
    verify_stream_playback_token,
    verify_stream_publish_token,
)
from app.services.private_membership import is_active_member, require_private_member_access
from app.services.wechat_shop_pilot import public_gate

_EMPTY_METRICS = {"orders": 0, "paid_orders": 0, "gross_amount": "0.00", "refund_amount": "0.00"}

router = APIRouter(tags=["直播间实时互动与推流"])
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Consumer = Annotated[User, Depends(get_current_consumer)]
OptionalConsumer = Annotated[User | None, Depends(get_optional_consumer)]


class CommentIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    content: str = Field(min_length=1, max_length=300)


class HostCommentIn(CommentIn):
    is_pinned: bool = False


class LikeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delta: int = Field(default=1, ge=1, le=20)


class FeaturedProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID | None = None


class PushCouponIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon_id: UUID | None = None


class MediaAuthIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    user: str | None = ""
    password: str | None = ""
    ip: str | None = ""
    action: str | None = ""
    path: str | None = ""
    protocol: str | None = ""
    id: str | None = ""
    query: str | None = ""


class MediaEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=256)
    event: Literal["ready", "not_ready"]


def _owned_session(db: Session, merchant_id: UUID, session_id: UUID, *, lock: bool = False) -> tuple[LiveSession, str]:
    query = (
        select(LiveSession, Store.name)
        .join(Store, LiveSession.store_id == Store.id)
        .where(LiveSession.id == session_id, Store.merchant_id == merchant_id)
    )
    row = db.execute(query.with_for_update(of=LiveSession) if lock else query).one_or_none()
    if row is None:
        raise HTTPException(404, "直播场次不存在")
    return row


def _public_session(db: Session, session_id: UUID) -> tuple[LiveSession, str]:
    gate, _ = public_gate(db)
    row = db.execute(
        select(LiveSession, Store.name)
        .join(Store, LiveSession.store_id == Store.id)
        .join(Merchant, Merchant.id == Store.merchant_id)
        .where(
            LiveSession.id == session_id,
            LiveSession.status.in_(PUBLIC_STATUSES),
            *public_store_conditions(),
            gate,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "直播场次不存在或未公开")
    return row


def _display_name(user: User) -> str:
    raw = (user.nickname or "").strip()
    if raw:
        return raw[:32]
    if user.phone and len(user.phone) >= 4:
        return f"自戎邻友{user.phone[-4:]}"
    return f"邻友{str(user.id)[:6]}"


def _record_viewer_join(session_id: UUID, current_viewers: int) -> tuple[int, int]:
    with SessionLocal() as db:
        row = db.scalar(select(LiveSession).where(LiveSession.id == session_id).with_for_update())
        if row is None:
            return current_viewers, 0
        row.total_view_count = int(row.total_view_count or 0) + 1
        row.peak_viewer_count = max(int(row.peak_viewer_count or 0), current_viewers)
        db.commit()
        return row.peak_viewer_count, row.total_view_count


def _build_room_state(db: Session, row: LiveSession, store_name: str, *, viewer_user_id: UUID | None = None, include_play_token: bool | None = None) -> dict:
    if include_play_token is None:
        include_play_token = get_settings().private_membership_gate_enabled
    recent_rows = list(
        reversed(
            db.scalars(
                select(LiveComment)
                .where(LiveComment.session_id == row.id, LiveComment.is_deleted.is_(False))
                .order_by(LiveComment.created_at.desc(), LiveComment.id.desc())
                .limit(50)
            ).all()
        )
    )
    pinned = db.scalar(
        select(LiveComment)
        .where(
            LiveComment.session_id == row.id,
            LiveComment.is_deleted.is_(False),
            LiveComment.is_pinned.is_(True),
        )
        .order_by(LiveComment.created_at.desc())
        .limit(1)
    )
    featured_product = db.scalar(public_session_products(select(Product), row.id).where(
        Product.id == row.featured_product_id,
    )) if row.featured_product_id else None
    active_coupon = active_live_coupon(db, row)
    muted = False
    if viewer_user_id is not None:
        muted = db.get(LiveRoomMute, (row.id, viewer_user_id)) is not None
    current_viewers = live_room_broker.viewer_count(row.id)
    return {
        "session_id": str(row.id),
        "store_id": str(row.store_id),
        "store_name": store_name,
        "status": row.status,
        "stream_mode": row.stream_mode,
        "stream_online": bool(row.stream_online),
        "playback": playback_descriptor(row, include_play_token=include_play_token),
        "viewer_count": current_viewers,
        "peak_viewer_count": max(int(row.peak_viewer_count or 0), current_viewers),
        "total_view_count": int(row.total_view_count or 0),
        "like_count": int(row.like_count or 0),
        "featured_product_id": str(featured_product.id) if featured_product else None,
        "featured_product": serialize_featured_product(featured_product),
        "active_coupon": serialize_coupon(active_coupon),
        "pinned_comment": serialize_comment(pinned) if pinned else None,
        "comments": [serialize_comment(item) for item in recent_rows],
        "muted": muted,
    }


@router.get("/live/sessions/{session_id}/room-state")
def get_public_room_state(session_id: UUID, db: Db, response: Response, viewer: OptionalConsumer = None):
    response.headers["Cache-Control"] = "no-store"
    require_private_member_access(db, viewer, action_label="观看直播")
    row, store_name = _public_session(db, session_id)
    return _build_room_state(db, row, store_name, viewer_user_id=viewer.id if viewer else None)


@router.post("/live/sessions/{session_id}/comments", status_code=201)
def post_consumer_comment(session_id: UUID, payload: CommentIn, db: Db, consumer: Consumer):
    require_private_member_access(db, consumer, action_label="参与直播互动")
    row, _ = _public_session(db, session_id)
    if row.status == "ended":
        raise HTTPException(409, "直播已结束，暂不可发送弹幕")
    if db.get(LiveRoomMute, (row.id, consumer.id)) is not None:
        raise HTTPException(403, "您已在本场直播中被禁言")
    if contains_blocked_live_words(payload.content):
        raise HTTPException(422, "弹幕包含受限词，请修改后再发送")
    if not check_live_rate_limit(f"comment:{row.id}:{consumer.id}", limit=3, window_seconds=5):
        raise HTTPException(429, "发言太快啦，请稍后再试")
    comment = LiveComment(
        session_id=row.id,
        user_id=consumer.id,
        sender_role="consumer",
        sender_name=_display_name(consumer),
        content=payload.content,
        is_pinned=False,
        is_deleted=False,
        created_at=utc_now(),
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    serialized = serialize_comment(comment)
    live_room_broker.publish_sync(row.id, {"type": "comment", "comment": serialized})
    return serialized


@router.post("/live/sessions/{session_id}/like")
def like_live_session(session_id: UUID, payload: LikeIn, db: Db, viewer: OptionalConsumer = None):
    require_private_member_access(db, viewer, action_label="参与直播互动")
    row, _ = _public_session(db, session_id)
    if row.status == "ended":
        raise HTTPException(409, "直播已结束")
    rl_actor = str(viewer.id) if viewer else "anon"
    if not check_live_rate_limit(f"like:{row.id}:{rl_actor}", limit=20, window_seconds=10):
        raise HTTPException(429, "点赞太快啦，请稍后再试")
    new_count = db.scalar(
        update(LiveSession)
        .where(LiveSession.id == row.id)
        .values(like_count=LiveSession.like_count + payload.delta)
        .returning(LiveSession.like_count)
    )
    db.commit()
    total = int(new_count or 0)
    live_room_broker.publish_sync(row.id, {"type": "like", "delta": payload.delta, "like_count": total})
    return {"session_id": str(row.id), "like_count": total}


def _room_state_snapshot(session_id: UUID) -> dict:
    with SessionLocal() as db:
        row, name = _public_session(db, session_id)
        return _build_room_state(db, row, name)


def _is_authorized_studio_host(db: Session, session_id: UUID, raw_token: str | None) -> bool:
    if not raw_token:
        return False
    try:
        key = jwt_key()
    except HTTPException:
        return False
    # Accept active approved merchant token (owner or bound host/owner staff) owning the session's store
    try:
        claims = jwt.decode(raw_token, key, algorithms=["HS256"], audience=TOKEN_AUDIENCE, issuer=TOKEN_ISSUER)
        uid = UUID(str(claims.get("sub")))
        merchant_id = UUID(str(claims.get("merchant_id")))
        session_merchant = db.scalar(
            select(Merchant)
            .join(Store, Store.merchant_id == Merchant.id)
            .join(LiveSession, LiveSession.store_id == Store.id)
            .where(
                LiveSession.id == session_id,
                Store.merchant_id == merchant_id,
                Merchant.status == "approved",
            )
        )
        if session_merchant is not None:
            actor = db.get(User, uid)
            if actor is not None and actor.is_active:
                if session_merchant.owner_user_id == uid:
                    return True
                staff = db.scalar(
                    select(MerchantStaffBinding.id).where(
                        MerchantStaffBinding.merchant_id == session_merchant.id,
                        MerchantStaffBinding.user_id == uid,
                        MerchantStaffBinding.is_active.is_(True),
                        MerchantStaffBinding.role.in_(("owner", "host")),
                    )
                )
                if staff is not None:
                    return True
    except (InvalidTokenError, ValueError, TypeError):
        pass
    # Accept active platform admin token
    try:
        claims = jwt.decode(raw_token, key, algorithms=["HS256"], audience=PLATFORM_AUDIENCE, issuer=TOKEN_ISSUER)
        uid = UUID(str(claims.get("sub")))
        user = db.get(User, uid)
        if user is not None and user.is_active and user.is_platform_admin:
            return True
    except (InvalidTokenError, ValueError, TypeError):
        pass
    return False


def _initial_room_state(session_id: UUID, raw_token: str | None = None) -> tuple[dict, bool]:
    with SessionLocal() as db:
        is_host = _is_authorized_studio_host(db, session_id, raw_token)
        viewer = None if is_host else (resolve_consumer_from_token_str(db, raw_token) if raw_token else None)
        if get_settings().private_membership_gate_enabled and not is_host:
            if viewer is None or not is_active_member(db, viewer.id):
                raise HTTPException(403, "membership_required")
        row, name = _public_session(db, session_id)
        return _build_room_state(db, row, name, viewer_user_id=viewer.id if viewer else None), is_host


def _verify_live_ws_access(session_id: UUID, raw_token: str | None, was_host: bool) -> str | None:
    """Periodically re-check membership or staff binding validity on long-lived live WS connections."""
    with SessionLocal() as db:
        if was_host:
            if not _is_authorized_studio_host(db, session_id, raw_token):
                return "商家主播身份或授权已变更，请重新进入中控台"
            return None
        if get_settings().private_membership_gate_enabled:
            viewer = resolve_consumer_from_token_str(db, raw_token) if raw_token else None
            if viewer is None or not is_active_member(db, viewer.id):
                return "您的私域会员资格已失效或被暂停，已退出直播间"
        return None


@router.websocket("/live/sessions/{session_id}/ws")
async def live_room_websocket(websocket: WebSocket, session_id: UUID):
    raw_token = websocket.query_params.get("token")
    try:
        initial_state, is_host = await asyncio.to_thread(_initial_room_state, session_id, raw_token)
    except HTTPException as exc:
        await websocket.close(code=4403 if exc.status_code in (401, 403) else 4404)
        return

    async def receive(queue: asyncio.Queue[str]):
        while True:
            if await websocket.receive_text() == "ping":
                revoked_reason = await asyncio.to_thread(_verify_live_ws_access, session_id, raw_token, is_host)
                if revoked_reason:
                    await websocket.send_json({"type": "access_revoked", "reason": revoked_reason})
                    await websocket.close(code=4403)
                    return
                await queue.put('{"type":"pong"}')

    async def send(queue: asyncio.Queue[str]):
        while True:
            await asyncio.wait_for(websocket.send_text(await queue.get()), timeout=10)

    async def access_watchdog():
        while True:
            await asyncio.sleep(30)
            revoked_reason = await asyncio.to_thread(_verify_live_ws_access, session_id, raw_token, is_host)
            if revoked_reason:
                await websocket.send_json({"type": "access_revoked", "reason": revoked_reason})
                await websocket.close(code=4403)
                return

    tasks = []
    try:
        count, queue = await live_room_broker.connect(session_id, websocket, snapshot=_room_state_snapshot)
        if not is_host:
            peak, total_views = await asyncio.to_thread(_record_viewer_join, session_id, count)
            initial_state["peak_viewer_count"] = max(int(initial_state.get("peak_viewer_count") or 0), peak)
            initial_state["total_view_count"] = max(int(initial_state.get("total_view_count") or 0), total_views)
        initial_state["viewer_count"] = count
        await websocket.send_json({"type": "init", "state": initial_state})
        tasks = [
            asyncio.create_task(receive(queue)),
            asyncio.create_task(send(queue)),
            asyncio.create_task(access_watchdog()),
        ]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (WebSocketDisconnect, OSError, asyncio.TimeoutError):
        pass
    finally:
        with CancelScope(shield=True):
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await live_room_broker.disconnect(session_id, websocket)


@router.get("/merchant/live/sessions/{session_id}/stream-config")
def get_merchant_stream_config(session_id: UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    had_key = bool(row.stream_key)
    config = merchant_stream_config(row)
    if not had_key:
        db.commit()
    return config


@router.post("/merchant/live/sessions/{session_id}/stream-key/rotate")
def rotate_merchant_stream_key(session_id: UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束，无法重置推流密钥")
    row.stream_key = generate_stream_key()
    row.stream_online = False
    db.commit()
    config = merchant_stream_config(row)
    live_room_broker.publish_sync(
        row.id,
        {
            "type": "stream_state",
            "playback": playback_descriptor(row, include_play_token=get_settings().private_membership_gate_enabled),
        },
    )
    return config


@router.get("/merchant/live/sessions/{session_id}/room-state")
def get_merchant_room_state(session_id: UUID, db: Db, auth: MerchantAuth, response: Response):
    require_merchant_roles(auth, "owner", "host")
    response.headers["Cache-Control"] = "no-store"
    row, store_name = _owned_session(db, auth.merchant.id, session_id)
    state = _build_room_state(db, row, store_name)
    coupons = db.scalars(
        available_live_coupons(row.store_id)
        .order_by(CouponCampaign.created_at.desc())
        .limit(30)
    ).all()
    muted_ids = [
        str(uid)
        for uid in db.scalars(select(LiveRoomMute.user_id).where(LiveRoomMute.session_id == row.id)).all()
    ]
    return {
        **state,
        "stream_config": merchant_stream_config(row),
        "available_coupons": [serialize_coupon(item) for item in coupons],
        "muted_user_ids": muted_ids,
        "metrics": session_metrics(db, [row.id]).get(row.id, _EMPTY_METRICS),
    }


@router.post("/merchant/live/sessions/{session_id}/featured-product")
def set_featured_product(session_id: UUID, payload: FeaturedProductIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束")
    product: Product | None = None
    if payload.product_id is not None:
        product = db.scalar(public_session_products(select(Product), row.id).where(Product.id == payload.product_id))
        if product is None:
            raise HTTPException(422, "只能讲解当前场次已挂载且可售的商品")
        if product.stock_quantity <= 0:
            raise HTTPException(409, "该商品已售罄，请先补库存后再设为讲解中")
    row.featured_product_id = payload.product_id
    db.commit()
    serialized = serialize_featured_product(product)
    live_room_broker.publish_sync(
        row.id,
        {
            "type": "featured_product",
            "featured_product_id": str(row.featured_product_id) if row.featured_product_id else None,
            "product": serialized,
        },
    )
    return {
        "session_id": str(row.id),
        "featured_product_id": str(row.featured_product_id) if row.featured_product_id else None,
        "product": serialized,
    }


@router.post("/merchant/live/sessions/{session_id}/push-coupon")
def push_live_coupon(session_id: UUID, payload: PushCouponIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束")
    campaign: CouponCampaign | None = None
    if payload.coupon_id is not None:
        campaign = db.get(CouponCampaign, payload.coupon_id, with_for_update=True)
        if campaign and campaign.scope_type == "store" and campaign.store_id != row.store_id:
            raise HTTPException(403, "只能推送本店或全平台优惠券")
        if not campaign or not db.scalar(available_live_coupons(row.store_id).where(CouponCampaign.id == payload.coupon_id)):
            raise HTTPException(422, "优惠券活动当前不可领取或不适用于直播间")
    row.active_coupon_id = payload.coupon_id
    db.commit()
    serialized = serialize_coupon(campaign)
    live_room_broker.publish_sync(row.id, {"type": "coupon_pushed", "coupon": serialized})
    return {"session_id": str(row.id), "active_coupon": serialized}


@router.post("/merchant/live/sessions/{session_id}/comments", status_code=201)
def post_host_comment(session_id: UUID, payload: HostCommentIn, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, store_name = _owned_session(db, auth.merchant.id, session_id)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束")
    if payload.is_pinned:
        db.execute(
            update(LiveComment)
            .where(LiveComment.session_id == row.id, LiveComment.is_pinned.is_(True))
            .values(is_pinned=False)
        )
    comment = LiveComment(
        session_id=row.id,
        user_id=auth.user.id,
        sender_role="merchant",
        sender_name=f"{store_name} · 主播",
        content=payload.content,
        is_pinned=payload.is_pinned,
        is_deleted=False,
        created_at=utc_now(),
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    serialized = serialize_comment(comment)
    live_room_broker.publish_sync(row.id, {"type": "comment", "comment": serialized})
    return serialized


@router.delete("/merchant/live/sessions/{session_id}/comments/{comment_id}", status_code=204)
def delete_host_comment(session_id: UUID, comment_id: UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id)
    comment = db.scalar(
        select(LiveComment).where(LiveComment.id == comment_id, LiveComment.session_id == row.id)
    )
    if comment is None:
        raise HTTPException(404, "弹幕不存在")
    comment.is_deleted = True
    comment.is_pinned = False
    db.commit()
    live_room_broker.publish_sync(row.id, {"type": "comment_deleted", "comment_id": str(comment_id)})


@router.post("/merchant/live/sessions/{session_id}/mutes/{user_id}", status_code=204)
def mute_viewer(session_id: UUID, user_id: UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束，无法操作禁言")
    if db.get(User, user_id) is None:
        raise HTTPException(404, "目标观众账号不存在")
    if db.get(LiveRoomMute, (row.id, user_id)) is None:
        db.add(LiveRoomMute(session_id=row.id, user_id=user_id, muted_at=utc_now()))
        db.commit()
    live_room_broker.publish_sync(row.id, {"type": "user_muted", "user_id": str(user_id), "muted": True})


@router.delete("/merchant/live/sessions/{session_id}/mutes/{user_id}", status_code=204)
def unmute_viewer(session_id: UUID, user_id: UUID, db: Db, auth: MerchantAuth):
    require_merchant_roles(auth, "owner", "host")
    row, _ = _owned_session(db, auth.merchant.id, session_id)
    db.execute(delete(LiveRoomMute).where(LiveRoomMute.session_id == row.id, LiveRoomMute.user_id == user_id))
    db.commit()
    live_room_broker.publish_sync(row.id, {"type": "user_muted", "user_id": str(user_id), "muted": False})


def _verify_media_secret(header_secret: str | None, query_secret: str | None = None) -> None:
    settings = get_settings()
    expected = settings.live_media_webhook_secret
    raw = expected.get_secret_value().strip() if expected is not None else ""
    if not raw:
        allow_empty = (
            settings.consumer_dev_auth_enabled
            or os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1"
            or os.environ.get("XIANLINJI_RUN_DB_TESTS") == "1"
        )
        if allow_empty:
            return
        raise HTTPException(503, "live media webhook secret not configured")
    provided = (header_secret or query_secret or "").strip()
    if not hmac.compare_digest(raw, provided):
        raise HTTPException(401, "invalid media webhook secret")


@router.post("/internal/live/media-auth")
def media_server_auth(
    payload: MediaAuthIn,
    db: Db,
    secret: str | None = Query(default=None),
    x_live_media_secret: Annotated[str | None, Header(alias="X-Live-Media-Secret")] = None,
):
    _verify_media_secret(x_live_media_secret, secret)
    stream_key = extract_stream_key_from_path(payload.path or "")
    if not stream_key:
        raise HTTPException(401, "missing stream key")
    row = db.scalar(select(LiveSession).where(LiveSession.stream_key == stream_key))
    if row is None or row.stream_mode != "self_hosted":
        raise HTTPException(401, "unknown stream")
    if payload.action in ("read", "playback"):
        if row.status == "ended":
            raise HTTPException(401, "session ended")
        pt = extract_query_param(payload.query or "", "pt")
        client_ip = (payload.ip or "").strip()
        if pt is not None:
            if not verify_stream_playback_token(stream_key, pt):
                raise HTTPException(401, "invalid playback token")
            grant_playback_lease(stream_key, client_ip)
            return {"ok": True}
        if get_settings().private_membership_gate_enabled:
            if has_playback_lease(stream_key, client_ip):
                return {"ok": True}
            raise HTTPException(401, "playback token required")
        return {"ok": True}
    if payload.action == "publish":
        if row.status == "ended":
            raise HTTPException(401, "session ended")
        token = extract_query_token(payload.query or "") or payload.password or payload.user
        if not verify_stream_publish_token(stream_key, token):
            raise HTTPException(401, "invalid publish token")
        return {"ok": True}
    raise HTTPException(401, "unsupported action")


@router.post("/internal/live/media-event")
def media_server_event(
    payload: MediaEventIn,
    db: Db,
    secret: str | None = Query(default=None),
    x_live_media_secret: Annotated[str | None, Header(alias="X-Live-Media-Secret")] = None,
):
    _verify_media_secret(x_live_media_secret, secret)
    stream_key = extract_stream_key_from_path(payload.path)
    if not stream_key:
        raise HTTPException(404, "stream not found")
    row = db.scalar(select(LiveSession).where(LiveSession.stream_key == stream_key).with_for_update())
    if row is None:
        raise HTTPException(404, "stream not found")
    if row.status == "ended" or row.stream_mode != "self_hosted":
        return {"ok": True, "session_id": str(row.id), "stream_online": False}
    row.stream_online = payload.event == "ready"
    db.commit()
    descriptor = playback_descriptor(row, include_play_token=get_settings().private_membership_gate_enabled)
    live_room_broker.publish_sync(row.id, {"type": "stream_state", "playback": descriptor})
    return {"ok": True, "session_id": str(row.id), "stream_online": row.stream_online}
