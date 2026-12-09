"""Real-time live room WebSocket, comments, likes, host studio controls, and MediaMTX webhooks."""

from __future__ import annotations

import hmac
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer
from app.core.security import MerchantIdentity, get_current_merchant
from app.db.session import SessionLocal, get_db
from app.models.coupon import CouponCampaign
from app.models.live import LiveComment, LiveRoomMute, LiveSession, LiveSessionProduct
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services.catalog import public_store_conditions
from app.services.live import PUBLIC_STATUSES, public_session_products, utc_now
from app.services.live_room import (
    ensure_stream_key,
    extract_query_token,
    extract_stream_key_from_path,
    generate_stream_key,
    live_room_broker,
    merchant_stream_config,
    playback_descriptor,
    serialize_comment,
    serialize_coupon,
    serialize_featured_product,
    verify_stream_publish_token,
)
from app.services.wechat_shop_pilot import public_gate

router = APIRouter(tags=["直播间实时互动与推流"])
Db = Annotated[Session, Depends(get_db)]
MerchantAuth = Annotated[MerchantIdentity, Depends(get_current_merchant)]
Consumer = Annotated[User, Depends(get_current_consumer)]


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
    user: str = ""
    password: str = ""
    ip: str = ""
    action: str = ""
    path: str = ""
    protocol: str = ""
    id: str = ""
    query: str = ""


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
        return f"鲜邻用户{user.phone[-4:]}"
    return f"邻友{str(user.id)[:6]}"


def _build_room_state(db: Session, row: LiveSession, store_name: str, *, viewer_user_id: UUID | None = None) -> dict:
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
    featured_product = db.get(Product, row.featured_product_id) if row.featured_product_id else None
    now = utc_now()
    active_coupon = db.get(CouponCampaign, row.active_coupon_id) if row.active_coupon_id else None
    if active_coupon is not None and active_coupon.ends_at <= now:
        active_coupon = None
    muted = False
    if viewer_user_id is not None:
        muted = db.get(LiveRoomMute, (row.id, viewer_user_id)) is not None
    return {
        "session_id": str(row.id),
        "store_id": str(row.store_id),
        "store_name": store_name,
        "status": row.status,
        "stream_mode": row.stream_mode,
        "stream_online": bool(row.stream_online),
        "playback": playback_descriptor(row),
        "viewer_count": live_room_broker.viewer_count(row.id),
        "like_count": int(row.like_count or 0),
        "featured_product_id": str(row.featured_product_id) if row.featured_product_id else None,
        "featured_product": serialize_featured_product(featured_product),
        "active_coupon": serialize_coupon(active_coupon),
        "pinned_comment": serialize_comment(pinned) if pinned else None,
        "comments": [serialize_comment(item) for item in recent_rows],
        "muted": muted,
    }


@router.get("/live/sessions/{session_id}/room-state")
def get_public_room_state(session_id: UUID, db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    row, store_name = _public_session(db, session_id)
    return _build_room_state(db, row, store_name)


@router.post("/live/sessions/{session_id}/comments", status_code=201)
def post_consumer_comment(session_id: UUID, payload: CommentIn, db: Db, consumer: Consumer):
    row, _ = _public_session(db, session_id)
    if row.status == "ended":
        raise HTTPException(409, "直播已结束，暂不可发送弹幕")
    if db.get(LiveRoomMute, (row.id, consumer.id)) is not None:
        raise HTTPException(403, "您已在本场直播中被禁言")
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
def like_live_session(session_id: UUID, payload: LikeIn, db: Db):
    row, _ = _public_session(db, session_id)
    if row.status == "ended":
        raise HTTPException(409, "直播已结束")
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


@router.websocket("/live/sessions/{session_id}/ws")
async def live_room_websocket(websocket: WebSocket, session_id: UUID):
    with SessionLocal() as db:
        row = db.execute(
            select(LiveSession, Store.name)
            .join(Store, LiveSession.store_id == Store.id)
            .where(LiveSession.id == session_id)
        ).one_or_none()
        if row is None:
            await websocket.close(code=4404)
            return
        session_row, store_name = row
        initial_state = _build_room_state(db, session_row, store_name)

    viewer_count = await live_room_broker.connect(session_id, websocket)
    initial_state["viewer_count"] = viewer_count
    try:
        await websocket.send_json({"type": "init", "state": initial_state})
        await live_room_broker.broadcast_viewer_count(session_id, exclude=websocket)
        while True:
            text = await websocket.receive_text()
            if text == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await live_room_broker.disconnect(session_id, websocket)


@router.get("/merchant/live/sessions/{session_id}/stream-config")
def get_merchant_stream_config(session_id: UUID, db: Db, auth: MerchantAuth):
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    had_key = bool(row.stream_key)
    config = merchant_stream_config(row)
    if not had_key:
        db.commit()
    return config


@router.post("/merchant/live/sessions/{session_id}/stream-key/rotate")
def rotate_merchant_stream_key(session_id: UUID, db: Db, auth: MerchantAuth):
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束，无法重置推流密钥")
    row.stream_key = generate_stream_key()
    row.stream_online = False
    db.commit()
    config = merchant_stream_config(row)
    live_room_broker.publish_sync(row.id, {"type": "stream_state", "playback": playback_descriptor(row)})
    return config


@router.get("/merchant/live/sessions/{session_id}/room-state")
def get_merchant_room_state(session_id: UUID, db: Db, auth: MerchantAuth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    row, store_name = _owned_session(db, auth.merchant.id, session_id)
    state = _build_room_state(db, row, store_name)
    now = utc_now()
    coupons = db.scalars(
        select(CouponCampaign)
        .where(
            CouponCampaign.ends_at > now,
            or_(
                and_(CouponCampaign.scope_type == "store", CouponCampaign.store_id == row.store_id),
                CouponCampaign.scope_type == "all",
            ),
        )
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
    }


@router.post("/merchant/live/sessions/{session_id}/featured-product")
def set_featured_product(session_id: UUID, payload: FeaturedProductIn, db: Db, auth: MerchantAuth):
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束")
    product: Product | None = None
    if payload.product_id is not None:
        mounted = db.scalar(
            select(LiveSessionProduct.product_id).where(
                LiveSessionProduct.session_id == row.id,
                LiveSessionProduct.product_id == payload.product_id,
            )
        )
        if mounted is None:
            raise HTTPException(422, "只能讲解当前场次已挂载的商品")
        product = db.scalar(public_session_products(select(Product), row.id).where(Product.id == payload.product_id))
        if product is None:
            product = db.get(Product, payload.product_id)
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
    row, _ = _owned_session(db, auth.merchant.id, session_id, lock=True)
    if row.status == "ended":
        raise HTTPException(409, "场次已结束")
    campaign: CouponCampaign | None = None
    if payload.coupon_id is not None:
        campaign = db.get(CouponCampaign, payload.coupon_id)
        if campaign is None or campaign.ends_at <= utc_now():
            raise HTTPException(422, "优惠券活动不存在或已过期")
        if campaign.scope_type == "store" and campaign.store_id != row.store_id:
            raise HTTPException(403, "只能推送本店或全平台优惠券")
    row.active_coupon_id = payload.coupon_id
    db.commit()
    serialized = serialize_coupon(campaign)
    live_room_broker.publish_sync(row.id, {"type": "coupon_pushed", "coupon": serialized})
    return {"session_id": str(row.id), "active_coupon": serialized}


@router.post("/merchant/live/sessions/{session_id}/comments", status_code=201)
def post_host_comment(session_id: UUID, payload: HostCommentIn, db: Db, auth: MerchantAuth):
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
    row, _ = _owned_session(db, auth.merchant.id, session_id)
    if db.get(LiveRoomMute, (row.id, user_id)) is None:
        db.add(LiveRoomMute(session_id=row.id, user_id=user_id, muted_at=utc_now()))
        db.commit()


@router.delete("/merchant/live/sessions/{session_id}/mutes/{user_id}", status_code=204)
def unmute_viewer(session_id: UUID, user_id: UUID, db: Db, auth: MerchantAuth):
    row, _ = _owned_session(db, auth.merchant.id, session_id)
    db.execute(delete(LiveRoomMute).where(LiveRoomMute.session_id == row.id, LiveRoomMute.user_id == user_id))
    db.commit()


def _verify_media_secret(header_secret: str | None) -> None:
    expected = get_settings().live_media_webhook_secret
    if expected is None:
        return
    raw = expected.get_secret_value()
    if raw and not hmac.compare_digest(raw, (header_secret or "").strip()):
        raise HTTPException(401, "invalid media webhook secret")


@router.post("/internal/live/media-auth")
def media_server_auth(
    payload: MediaAuthIn,
    db: Db,
    x_live_media_secret: Annotated[str | None, Header(alias="X-Live-Media-Secret")] = None,
):
    _verify_media_secret(x_live_media_secret)
    stream_key = extract_stream_key_from_path(payload.path)
    if not stream_key:
        raise HTTPException(401, "missing stream key")
    row = db.scalar(select(LiveSession).where(LiveSession.stream_key == stream_key))
    if row is None:
        raise HTTPException(401, "unknown stream")
    if payload.action in ("read", "playback"):
        if row.status == "ended":
            raise HTTPException(401, "session ended")
        return {"ok": True}
    if payload.action == "publish":
        if row.status == "ended":
            raise HTTPException(401, "session ended")
        token = extract_query_token(payload.query) or payload.password or payload.user
        if not verify_stream_publish_token(stream_key, token):
            raise HTTPException(401, "invalid publish token")
        return {"ok": True}
    raise HTTPException(401, "unsupported action")


@router.post("/internal/live/media-event")
def media_server_event(
    payload: MediaEventIn,
    db: Db,
    x_live_media_secret: Annotated[str | None, Header(alias="X-Live-Media-Secret")] = None,
):
    _verify_media_secret(x_live_media_secret)
    stream_key = extract_stream_key_from_path(payload.path)
    if not stream_key:
        raise HTTPException(404, "stream not found")
    row = db.scalar(select(LiveSession).where(LiveSession.stream_key == stream_key))
    if row is None:
        raise HTTPException(404, "stream not found")
    row.stream_online = payload.event == "ready"
    db.commit()
    descriptor = playback_descriptor(row)
    live_room_broker.publish_sync(row.id, {"type": "stream_state", "playback": descriptor})
    return {"ok": True, "session_id": str(row.id), "stream_online": row.stream_online}
