"""Account-scoped inbox and platform announcements."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.consumer_auth import get_current_consumer
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.consumer_message import (
    ConsumerMessage, ConsumerMessagePreference, ConsumerMessageRead, WechatSubscribeAuthorization,
)
from app.models.user import User
from app.services.consumer_inbox import CATEGORIES, Category, add_consumer_message, inbox_preference
from app.services.wechat_subscribe import (
    SubscribeScene, dispatch_pending_subscribe_deliveries, record_subscribe_grants,
)

router = APIRouter(tags=["消息通知"])
Db = Annotated[Session, Depends(get_db)]
Consumer = Annotated[User, Depends(get_current_consumer)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
INBOX = "/consumer/inbox"
ANNOUNCEMENTS = "/platform/inbox/announcements"


class PreferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order: bool
    offers: bool
    live: bool
    system: bool


class AnnouncementIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    title: str = Field(min_length=2, max_length=90)
    body: str = Field(min_length=5, max_length=800)
    category: Literal["system", "offers"] = "system"


class SubscribeGrantItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scene: SubscribeScene
    template_id: str = Field(min_length=6, max_length=128)
    accepted: bool = True


class SubscribeGrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grants: list[SubscribeGrantItem] = Field(min_length=1, max_length=10)


def visible_messages(user_id: UUID):
    return or_(ConsumerMessage.user_id == user_id, ConsumerMessage.user_id.is_(None))


def read_join(user_id: UUID):
    return and_(ConsumerMessageRead.message_id == ConsumerMessage.id, ConsumerMessageRead.user_id == user_id)


def inbox_counts(db: Session, user_id: UUID, preferences: dict):
    unread = dict(db.execute(select(ConsumerMessage.category, func.count(ConsumerMessage.id)).outerjoin(
        ConsumerMessageRead, read_join(user_id),
    ).where(visible_messages(user_id), ConsumerMessageRead.message_id.is_(None))
        .group_by(ConsumerMessage.category)).all())
    return {key: unread.get(key, 0) if preferences[key] else 0 for key in CATEGORIES}


@router.get(INBOX)
def inbox(db: Db, user: Consumer, response: Response, category: Category | None = None, unread: bool = False,
          limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    preferences = inbox_preference(db, user.id)
    counts = inbox_counts(db, user.id, preferences)
    allowed = [key for key, enabled in preferences.items() if enabled and (not category or category == key)]
    statement = select(ConsumerMessage, ConsumerMessageRead.read_at).outerjoin(
        ConsumerMessageRead, read_join(user.id),
    ).where(visible_messages(user.id), ConsumerMessage.category.in_(allowed))
    if unread:
        statement = statement.where(ConsumerMessageRead.message_id.is_(None))
    rows = db.execute(statement.order_by(ConsumerMessage.created_at.desc(), ConsumerMessage.id.desc())
                      .offset(offset).limit(limit + 1)).all()
    return {"items": [{"id": message.id, "category": message.category, "title": message.title, "body": message.body,
                       "target": message.target, "created_at": message.created_at, "read_at": read_at}
                      for message, read_at in rows[:limit]], "unread": counts, "has_more": len(rows) > limit}


@router.put(INBOX + "/messages/{message_id}/read", status_code=204)
def mark_read(message_id: UUID, db: Db, user: Consumer):
    if db.scalar(select(ConsumerMessage.id).where(ConsumerMessage.id == message_id, visible_messages(user.id))) is None:
        raise HTTPException(404, "消息不存在")
    db.execute(insert(ConsumerMessageRead).values(user_id=user.id, message_id=message_id).on_conflict_do_nothing())
    db.commit()


@router.put(INBOX + "/read-all")
def mark_all_read(db: Db, user: Consumer, response: Response, category: Category | None = None):
    response.headers["Cache-Control"] = "no-store"
    preferences = inbox_preference(db, user.id)
    allowed = [key for key, enabled in preferences.items() if enabled and (not category or category == key)]
    marked = 0
    if allowed:
        unread_ids = db.scalars(
            select(ConsumerMessage.id)
            .outerjoin(ConsumerMessageRead, read_join(user.id))
            .where(
                visible_messages(user.id),
                ConsumerMessage.category.in_(allowed),
                ConsumerMessageRead.message_id.is_(None),
            )
        ).all()
        if unread_ids:
            inserted = db.scalars(
                insert(ConsumerMessageRead)
                .values([{"user_id": user.id, "message_id": mid} for mid in unread_ids])
                .on_conflict_do_nothing()
                .returning(ConsumerMessageRead.message_id)
            ).all()
            marked = len(inserted)
            db.commit()
    return {"marked": marked, "unread": inbox_counts(db, user.id, preferences)}


@router.get(INBOX + "/preferences")
def get_preferences(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return inbox_preference(db, user.id)


@router.put(INBOX + "/preferences")
def put_preferences(payload: PreferenceIn, db: Db, user: Consumer):
    values = payload.model_dump()
    db.execute(insert(ConsumerMessagePreference).values(user_id=user.id, **values)
               .on_conflict_do_update(index_elements=[ConsumerMessagePreference.user_id], set_=values))
    db.commit()
    return values


def _sub_view(row: WechatSubscribeAuthorization) -> dict:
    return {
        "scene": row.scene,
        "template_id": row.template_id,
        "remaining_count": row.remaining_count,
        "updated_at": row.updated_at,
    }


@router.get(INBOX + "/subscribe-auth")
def get_subscribe_auth(db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(WechatSubscribeAuthorization)
        .where(WechatSubscribeAuthorization.user_id == user.id)
        .order_by(WechatSubscribeAuthorization.scene, WechatSubscribeAuthorization.template_id)
    ).all()
    return {"items": [_sub_view(row) for row in rows]}


@router.post(INBOX + "/subscribe-auth")
def save_subscribe_auth(payload: SubscribeGrantIn, db: Db, user: Consumer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = record_subscribe_grants(db, user.id, [item.model_dump() for item in payload.grants])
    db.commit()
    return {"items": [_sub_view(row) for row in rows]}


@router.post("/platform/inbox/subscribe-dispatch")
def trigger_subscribe_dispatch(db: Db, admin: Admin, limit: int = Query(50, ge=1, le=200)):
    return dispatch_pending_subscribe_deliveries(db, limit=limit)


@router.get(ANNOUNCEMENTS)
def announcements(db: Db, admin: Admin, offset: int = Query(0, ge=0)):
    rows = db.scalars(select(ConsumerMessage).where(ConsumerMessage.user_id.is_(None))
                     .order_by(ConsumerMessage.created_at.desc(), ConsumerMessage.id.desc()).offset(offset).limit(31)).all()
    return {"items": [announcement(row) for row in rows[:30]], "has_more": len(rows) > 30}


def announcement(row: ConsumerMessage):
    return {"id": row.id, "title": row.title, "body": row.body, "category": row.category, "created_at": row.created_at}


@router.post(ANNOUNCEMENTS, status_code=201)
def publish_announcement(payload: AnnouncementIn, db: Db, admin: Admin):
    key = f"announcement:{payload.request_id}"
    add_consumer_message(db, user_id=None, event_key=key, category=payload.category, title=payload.title, body=payload.body)
    row = db.scalar(select(ConsumerMessage).where(ConsumerMessage.event_key == key))
    if (row.title, row.body, row.category) != (payload.title, payload.body, payload.category):
        raise HTTPException(409, "该发布请求已用于其他公告")
    db.commit()
    return announcement(row)
