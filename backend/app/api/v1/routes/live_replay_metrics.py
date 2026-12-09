"""Playback reporting and role-scoped replay statistics."""

from datetime import datetime, time, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, distinct, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.api.v1.routes.live import Admin, Db, MerchantAuth, owned_session
from app.api.v1.routes.live_replays import visible_replay
from app.core.consumer_auth import consumer_bearer, get_consumer_credential, get_consumer_identity
from app.models.live import LiveSession
from app.models.live_replay import LiveReplayViewing as Viewing
from app.services import live_replay_media as media
from app.services.live import utc_now
from app.services.wechat_time import SHANGHAI

router = APIRouter(tags=["直播回放观看统计"])
Window = Literal["7d", "30d", "all"]
OptionalCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(consumer_bearer)]


class ViewingSample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    play_id: UUID
    guest_id: UUID | None = None
    grant: str = Field(min_length=20, max_length=1024)
    played_ms: int = Field(ge=0, le=43200000, strict=True)
    ended: bool = Field(strict=True)


@router.post("/live/replays/{session_id}/viewing", status_code=204)
def report_viewing(session_id: UUID, payload: ViewingSample, db: Db, credentials: OptionalCredentials):
    now = utc_now()
    _, _, replay = visible_replay(db, session_id, now)
    claims = media.playback_claims(payload.grant, session_id, replay.publication_id) if replay.publication_id else None
    grant_start = media.grant_started_at(claims) if claims else None
    if grant_start is None:
        raise HTTPException(403, "回放播放凭证已失效")
    if credentials:
        user = get_consumer_identity(get_consumer_credential(credentials), db)
        identity = f"account:{user.id}"
    elif payload.guest_id is not None:
        identity = f"guest:{payload.guest_id}"
    else:
        raise HTTPException(422, "缺少观看设备编号")

    viewer_key = sha256(f"replay:{session_id}:{identity}".encode()).hexdigest()
    db.execute(insert(Viewing).values(
        id=payload.play_id, replay_id=session_id, recording_id=replay.recording_id, viewer_key=viewer_key,
        started_at=now, duration_ms=replay.duration_seconds * 1000,
    ).on_conflict_do_nothing(index_elements=[Viewing.id]))
    row = db.get(Viewing, payload.play_id, with_for_update=True)
    if (row.replay_id, row.recording_id, row.viewer_key) != (session_id, replay.recording_id, viewer_key):
        raise HTTPException(409, "此播放记录属于另一观看会话")

    # Allow up to 2× playback speed and a small timing tolerance for the first frame.
    # The initial grant time covers the first few frames before a row exists.
    session_start = min(row.started_at, grant_start)
    elapsed_ms = max(0, int((now - session_start).total_seconds() * 1000))
    row.played_ms = max(row.played_ms, min(payload.played_ms, row.duration_ms, elapsed_ms * 2 + 1800))
    row.ended = row.ended or payload.ended
    db.commit()


def metrics(db: Db, replay_id: UUID, window: Window, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    today = utc_now().astimezone(SHANGHAI).date()
    days = {"7d": 7, "30d": 30}.get(window)
    first_day = today - timedelta(days=days - 1) if days else None
    completed = and_(Viewing.ended.is_(True), Viewing.played_ms * 10 >= Viewing.duration_ms * 9)
    effective = or_(Viewing.played_ms >= 10000, completed)
    query = select(
        func.count(distinct(Viewing.viewer_key)).filter(Viewing.played_ms >= 250),
        func.count(Viewing.id).filter(effective),
        func.count(Viewing.id).filter(completed),
    ).where(Viewing.replay_id == replay_id)
    if first_day is not None:
        query = query.where(Viewing.started_at >= datetime.combine(first_day, time.min, SHANGHAI))
    query = query.where(Viewing.started_at < datetime.combine(today + timedelta(days=1), time.min, SHANGHAI))
    viewers, effective_plays, completed_plays = db.execute(query).one()
    return {"window": window, "first_day": first_day, "last_day": today, "viewers": viewers,
            "effective_plays": effective_plays, "completed_plays": completed_plays,
            "completion_bps": (completed_plays * 10000 + effective_plays // 2) // effective_plays if effective_plays else None}


@router.get("/merchant/live/sessions/{session_id}/replay/metrics")
def merchant_metrics(session_id: UUID, db: Db, auth: MerchantAuth, response: Response, window: Window = "7d"):
    owned_session(db, auth.merchant.id, session_id)
    return metrics(db, session_id, window, response)


@router.get("/platform/live/sessions/{session_id}/replay/metrics")
def platform_metrics(session_id: UUID, db: Db, admin: Admin, response: Response, window: Window = "7d"):
    if db.get(LiveSession, session_id) is None:
        raise HTTPException(404, "直播场次不存在")
    return metrics(db, session_id, window, response)
