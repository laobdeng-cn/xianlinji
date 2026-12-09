"""Account-scoped replay progress and watch history."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, case, or_, select, tuple_

from app.api.v1.routes.live_replays import Db, Limit, Topic, public_view, unavailable, visible_rows
from app.core.consumer_auth import get_current_consumer
from app.models.live import LiveSession
from app.models.live_replay import ConsumerReplayWatch as Watch, LiveReplay
from app.models.merchant import Merchant
from app.models.store import Store
from app.models.user import User
from app.services.catalog import public_store_conditions
from app.services.live import utc_now

router = APIRouter(prefix="/consumer/replays", tags=["回放观看记录"])
Consumer = Annotated[User, Depends(get_current_consumer)]


class ProgressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recording_id: UUID
    operation_id: UUID
    expected_revision: int = Field(ge=0, le=2147483646, strict=True)
    seconds: int = Field(ge=0, le=43200, strict=True)
    finished: bool = Field(strict=True)


def progress(watch: Watch, replay: LiveReplay):
    return {"seconds": min(watch.seconds, replay.duration_seconds), "finished": watch.finished}


def watch_state(watch: Watch | None, replay: LiveReplay):
    return {"recording_id": replay.recording_id, "revision": watch.revision if watch else 0,
            "watch": progress(watch, replay) if watch and watch.recording_id == replay.recording_id else None}


def current_replay(db: Db, replay_id: UUID, *, lock: bool = False):
    query = visible_rows(utc_now()).where(LiveReplay.session_id == replay_id)
    row = db.execute(query.with_for_update(read=True, of=LiveReplay) if lock else query).one_or_none()
    if row is None:
        raise unavailable()
    return row


@router.get("/history")
def history(db: Db, user: Consumer, response: Response, limit: Limit = 12, topic: Topic | None = None,
            q: Annotated[str, Query(max_length=80)] = "", cursor: Annotated[str | None, Query(max_length=96)] = None):
    response.headers["Cache-Control"] = "private, no-store"
    now = utc_now()
    availability = case(
        (~and_(LiveSession.status == "ended", LiveSession.ended_at.is_not(None), *public_store_conditions()), "unavailable"),
        (LiveReplay.status == "withdrawn", "withdrawn"),
        (LiveReplay.status != "published", "unavailable"),
        (LiveReplay.expires_at <= now, "expired"),
        (LiveReplay.recording_id != Watch.recording_id, "updated"),
        else_="playable",
    )
    statement = (
        select(Watch, LiveReplay, LiveSession, Store.name, availability)
        .join(LiveReplay, LiveReplay.session_id == Watch.replay_id)
        .join(LiveSession, LiveSession.id == LiveReplay.session_id)
        .join(Store, Store.id == LiveSession.store_id)
        .join(Merchant, Merchant.id == Store.merchant_id)
        .where(Watch.user_id == user.id)
    )
    if topic is not None:
        statement = statement.where(Watch.topic == topic)
    if keyword := q.strip():
        statement = statement.where(or_(*(field.icontains(keyword, autoescape=True) for field in (
            Watch.title, Watch.store_name, Watch.topic,
        ))))
    if cursor is not None:
        try:
            stamp, identifier = cursor.split("~", 1)
            anchor = datetime.fromisoformat(stamp), UUID(identifier)
            if anchor[0].utcoffset() is None:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, "无效的观看记录分页位置") from exc
        statement = statement.where(tuple_(Watch.watched_at, Watch.replay_id) < anchor)
    rows = db.execute(statement.order_by(Watch.watched_at.desc(), Watch.replay_id.desc()).limit(limit + 1)).all()
    items = [{
        "id": watch.replay_id, "title": watch.title, "store_name": watch.store_name, "topic": watch.topic,
        "availability": status, "watched_at": watch.watched_at,
        "watch": progress(watch, replay) if status == "playable" else None,
        "replay": public_view(session, name, replay) if status in ("playable", "updated") else None,
    } for watch, replay, session, name, status in rows[:limit]]
    next_cursor = None
    if len(rows) > limit:
        anchor = rows[limit - 1][0]
        next_cursor = f"{anchor.watched_at.isoformat()}~{anchor.replay_id}"
    return {"items": items, "next_cursor": next_cursor}


@router.get("/{replay_id}/watch")
def read_watch(replay_id: UUID, db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    _, _, replay = current_replay(db, replay_id)
    return watch_state(db.get(Watch, (user.id, replay_id)), replay)


@router.put("/{replay_id}/watch")
def put_watch(replay_id: UUID, payload: ProgressUpdate, db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    user_id = user.id
    db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    session, name, replay = current_replay(db, replay_id, lock=True)
    watch = db.get(Watch, (user_id, replay_id))
    state = watch_state(watch, replay)
    if payload.recording_id != replay.recording_id:
        return {**state, "applied": False}
    seconds = replay.duration_seconds if payload.finished else min(payload.seconds, replay.duration_seconds)
    if watch and watch.operation_id == payload.operation_id:
        return {**state, "applied": state["watch"] == {"seconds": seconds, "finished": payload.finished}}
    if payload.expected_revision != state["revision"]:
        return {**state, "applied": False}

    if watch is None:
        watch = Watch(user_id=user_id, replay_id=replay_id)
        db.add(watch)
    watch.recording_id = replay.recording_id
    watch.operation_id = payload.operation_id
    watch.seconds, watch.finished, watch.revision = seconds, payload.finished, state["revision"] + 1
    watch.title, watch.store_name, watch.topic = session.title, name, replay.topic
    watch.watched_at = utc_now()
    result = watch_state(watch, replay)
    db.commit()
    return {**result, "applied": True}
