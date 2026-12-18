"""Merchant replay management and gated public playback."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.v1.routes.live import Db, Limit, MerchantAuth, Offset, owned_session, public_rows
from app.core.consumer_auth import get_optional_consumer
from app.core.product_images import jpeg_preview_response, save_product_image
from app.models.live import LiveSession, LiveSessionProduct
from app.models.live_replay import LiveReplay
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.schemas.catalog import ProductOut
from app.services import live_replay_media as media
from app.services.live import public_session_products, utc_now
from app.services.private_membership import require_private_member_access

router = APIRouter(tags=["直播回放"])
MERCHANT = "/merchant/live/sessions/{session_id}/replay"
PUBLIC = "/live/replays"
Topic = Literal["农产直供", "产地溯源", "种养科普", "活动专场"]


class ReplayDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration_seconds: int = Field(ge=1, le=43200)
    expires_at: AwareDatetime
    topic: Topic | None = None


class ReplayAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["publish", "withdraw"]


def merchant_view(row: LiveReplay | None) -> dict | None:
    if row is None:
        return None
    return {"status": row.status, "topic": row.topic, "duration_seconds": row.duration_seconds, "expires_at": row.expires_at,
            "published_at": row.published_at, "has_video": row.video_key is not None,
            "has_cover": row.cover_key is not None, "expired": row.expires_at <= utc_now()}


def ended_session(db: Session, auth: MerchantAuth, session_id: UUID, *, lock: bool = False) -> None:
    session, _ = owned_session(db, auth.merchant.id, session_id, lock=lock)
    if session.status != "ended" or session.ended_at is None:
        raise HTTPException(409, "直播场次结束后才能管理回放")


def editable_replay(db: Session, session_id: UUID) -> LiveReplay | None:
    row = db.get(LiveReplay, session_id)
    if row and row.status == "published":
        raise HTTPException(409, "请先撤下回放，再修改资料或替换文件")
    return row


@router.get(MERCHANT)
def merchant_replay(session_id: UUID, db: Db, auth: MerchantAuth, response: Response):
    ended_session(db, auth, session_id)
    response.headers["Cache-Control"] = "no-store"
    return {"replay": merchant_view(db.get(LiveReplay, session_id))}


@router.put(MERCHANT)
def save_draft(session_id: UUID, payload: ReplayDraft, db: Db, auth: MerchantAuth):
    ended_session(db, auth, session_id, lock=True)
    row = editable_replay(db, session_id)
    if row is None:
        row = LiveReplay(session_id=session_id, status="draft")
        db.add(row)
    row.duration_seconds, row.expires_at = payload.duration_seconds, payload.expires_at
    if payload.topic is not None:
        row.topic = payload.topic
    db.commit()
    return {"replay": merchant_view(row)}


@router.put(MERCHANT + "/media/{kind}")
def upload_media(session_id: UUID, kind: Literal["video", "cover"], file: Annotated[UploadFile, File()],
                 db: Db, auth: MerchantAuth):
    ended_session(db, auth, session_id, lock=True)
    row = editable_replay(db, session_id)
    if row is None:
        raise HTTPException(409, "请先保存回放资料")
    field = "video_key" if kind == "video" else "cover_key"
    previous = getattr(row, field)
    key = media.save_video(file) if kind == "video" else save_product_image(file, directory=media.MEDIA_DIR)
    setattr(row, field, key)
    if kind == "video":
        row.recording_id = uuid4()
    try:
        db.flush()
    except Exception:
        media.discard(key)
        raise
    db.commit()
    media.discard(previous)
    return {"replay": merchant_view(row)}


@router.post(MERCHANT + "/state")
def change_state(session_id: UUID, payload: ReplayAction, db: Db, auth: MerchantAuth):
    ended_session(db, auth, session_id, lock=True)
    row = db.get(LiveReplay, session_id)
    if row is None:
        raise HTTPException(404, "请先保存回放资料")
    if payload.action == "withdraw":
        if row.status == "draft":
            raise HTTPException(409, "请先发布回放")
        row.status = "withdrawn"
    else:
        now = utc_now()
        if row.expires_at <= now:
            raise HTTPException(422, "请设置未来的可观看截止时间")
        if not media.media_path(row.video_key, video=True) or not media.media_path(row.cover_key, video=False):
            raise HTTPException(422, "请上传回放视频和封面")
        if db.scalar(public_rows().with_only_columns(LiveSession.id).where(LiveSession.id == session_id)) is None:
            raise HTTPException(409, "店铺当前不可公开展示")
        if row.status != "published":
            row.status, row.published_at, row.publication_id = "published", now, uuid4()
    db.commit()
    return {"replay": merchant_view(row)}


def visible_rows(now: datetime):
    return (public_rows().add_columns(LiveReplay)
            .join(LiveReplay, LiveReplay.session_id == LiveSession.id)
            .where(LiveSession.status == "ended", LiveSession.ended_at.is_not(None),
                   LiveReplay.status == "published", LiveReplay.expires_at > now))


def unavailable() -> HTTPException:
    return HTTPException(404, "回放不存在或已失效", headers=media.NO_STORE)


def visible_replay(db: Session, session_id: UUID, now: datetime):
    row = db.execute(visible_rows(now).where(LiveReplay.session_id == session_id)).one_or_none()
    if row is None:
        raise unavailable()
    return row


def public_view(session: LiveSession, name: str, replay: LiveReplay) -> dict:
    return {"id": session.id, "session_id": session.id, "store_id": session.store_id, "store_name": name,
            "title": session.title, "description": session.description, "topic": replay.topic, "started_at": session.started_at,
            "recording_id": replay.recording_id,
            "ended_at": session.ended_at, "duration_seconds": replay.duration_seconds,
            "expires_at": replay.expires_at, "published_at": replay.published_at,
            "cover_url": f"/api/v1{PUBLIC}/{session.id}/cover"}


@router.get(PUBLIC)
def list_replays(db: Db, response: Response, limit: Limit = 20, offset: Offset = 0,
                 topic: Topic | None = None, q: Annotated[str, Query(max_length=80)] = "",
                 ids: Annotated[list[UUID] | None, Query(max_length=48)] = None,
                 cursor: Annotated[str | None, Query(max_length=80)] = None):
    anchor = None
    if cursor is not None:
        try:
            stamp, session_id = cursor.split("~", 1)
            anchor = datetime.fromisoformat(stamp), UUID(session_id)
            if offset or anchor[0].utcoffset() is None:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, "无效的回放分页位置") from exc
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    response.headers.update(media.NO_STORE)
    query = visible_rows(utc_now())
    if topic is not None:
        query = query.where(LiveReplay.topic == topic)
    if keyword := q.strip():
        query = query.where(or_(*(column.icontains(keyword, autoescape=True) for column in (
            LiveSession.title, LiveSession.description, Store.name, LiveReplay.topic,
        ))))
    if ids is not None:
        query = query.where(LiveSession.id.in_(ids))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    if anchor is not None:
        stamp, session_id = anchor
        query = query.where(or_(LiveReplay.published_at < stamp,
                                (LiveReplay.published_at == stamp) & (LiveSession.id > session_id)))
    items = db.execute(query.order_by(LiveReplay.published_at.desc(), LiveSession.id)
                       .offset(offset).limit(limit + 1)).all()
    next_cursor = None
    if len(items) > limit:
        last = items[limit - 1][2]
        next_cursor = f"{last.published_at.isoformat()}~{last.session_id}"
    return {"items": [public_view(*row) for row in items[:limit]], "total": total, "next_cursor": next_cursor}


@router.get(PUBLIC + "/{session_id}")
def replay_detail(session_id: UUID, db: Db, response: Response):
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    response.headers.update(media.NO_STORE)
    now = utc_now()
    session, store_name, replay = visible_replay(db, session_id, now)
    products = db.scalars(public_session_products(select(Product), session_id)
                          .where(Product.store_id == session.store_id).order_by(LiveSessionProduct.position)).all()
    mounted = db.scalar(select(func.count()).select_from(LiveSessionProduct)
                        .join(Product, Product.id == LiveSessionProduct.product_id)
                        .where(LiveSessionProduct.session_id == session_id, Product.store_id == session.store_id))
    return {**public_view(session, store_name, replay), "server_time": now,
            "products": [ProductOut.model_validate(item) for item in products],
            "unavailable_product_count": mounted - len(products)}


@router.get(PUBLIC + "/{session_id}/cover")
def cover(session_id: UUID, db: Db):
    _, _, row = visible_replay(db, session_id, utc_now())
    if (path := media.media_path(row.cover_key, video=False)) is None:
        raise unavailable()
    response = jpeg_preview_response(path.name, directory=media.MEDIA_DIR)
    response.headers.update(media.NO_STORE)
    return response


@router.post(PUBLIC + "/{session_id}/playback")
def issue_playback(
    session_id: UUID,
    db: Db,
    response: Response,
    viewer: Annotated[User | None, Depends(get_optional_consumer)] = None,
):
    require_private_member_access(db, viewer, action_label="观看直播回放")
    now = utc_now()
    _, _, row = visible_replay(db, session_id, now)
    if row.publication_id is None or media.media_path(row.video_key, video=True) is None:
        raise unavailable()
    expires_at = min(row.expires_at, now + media.PLAYBACK_TTL)
    token = media.playback_token(session_id, row.publication_id, expires_at, now)
    response.headers.update(media.NO_STORE)
    return {"playback_url": f"/api/v1{PUBLIC}/{session_id}/video?grant={token}", "grant": token, "recording_id": row.recording_id,
            "expires_at": expires_at, "server_time": now}


@router.api_route(PUBLIC + "/{session_id}/video", methods=["GET", "HEAD"])
def video(session_id: UUID, db: Db, grant: Annotated[str, Query(max_length=1024)] = ""):
    _, _, row = visible_replay(db, session_id, utc_now())
    if row.publication_id is None or media.playback_claims(grant, session_id, row.publication_id) is None:
        raise unavailable()
    path = media.media_path(row.video_key, video=True)
    if path is None:
        raise unavailable()
    return FileResponse(path, media_type="video/mp4", headers=media.NO_STORE)
