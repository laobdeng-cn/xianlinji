"""Consumer device/session management, security audit history, and support feedback tickets."""

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.consumer_auth import (
    ConsumerCredential, create_consumer_token, get_consumer_credential, get_current_consumer,
)
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.consumer_access import (
    ConsumerFeedbackTicket, ConsumerSecurityEvent, ConsumerSession, ConsumerSessionRevocation,
)
from app.models.order import ConsumerOrder
from app.models.user import User
from app.services.consumer_inbox import add_consumer_message
from app.services.consumer_security import record_issued_session, record_security_event

router = APIRouter(tags=["账号安全与反馈"])
Db = Annotated[Session, Depends(get_db)]
Buyer = Annotated[User, Depends(get_current_consumer)]
Credential = Annotated[ConsumerCredential, Depends(get_consumer_credential)]
Admin = Annotated[User, Depends(get_current_platform_admin)]
FeedbackCategory = Literal["order", "delivery", "after_sale", "invoice", "account", "suggestion", "other"]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: FeedbackCategory = "other"
    content: str = Field(min_length=5, max_length=1000)
    contact: str | None = Field(default=None, max_length=64)
    order_id: uuid.UUID | None = None


class FeedbackReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reply: str = Field(min_length=2, max_length=1000)
    status: Literal["replied", "closed"] = "replied"


def _session_view(row: ConsumerSession, credential: ConsumerCredential, user: User, revoked_ids: set[uuid.UUID], now: datetime) -> dict:
    revoked = bool(
        row.revoked_at is not None
        or row.token_id in revoked_ids
        or row.session_version != user.consumer_session_version
    )
    active = (not revoked) and row.expires_at > now
    return {
        "token_id": row.token_id,
        "provider": row.provider,
        "device_label": row.device_label,
        "ip_hint": row.ip_hint,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "revoked_at": row.revoked_at,
        "is_current": row.token_id == credential.token_id,
        "is_active": active,
    }


def _feedback_view(row: ConsumerFeedbackTicket) -> dict:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "category": row.category,
        "content": row.content,
        "contact": row.contact,
        "order_id": row.order_id,
        "status": row.status,
        "platform_reply": row.platform_reply,
        "replied_at": row.replied_at,
        "created_at": row.created_at,
    }


@router.get("/consumer/security/sessions")
def list_sessions(db: Db, user: Buyer, credential: Credential, response: Response, limit: int = Query(20, ge=1, le=50)):
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(ConsumerSession)
        .where(ConsumerSession.user_id == user.id)
        .order_by(ConsumerSession.created_at.desc())
        .limit(limit)
    ).all()
    revoked_ids = set(db.scalars(
        select(ConsumerSessionRevocation.token_id).where(ConsumerSessionRevocation.user_id == user.id)
    ).all())
    items = [_session_view(row, credential, user, revoked_ids, now) for row in rows]
    return {"items": items, "current_token_id": credential.token_id}


@router.delete("/consumer/security/sessions/{token_id}", status_code=204)
def revoke_specific_session(token_id: uuid.UUID, request: Request, db: Db, user: Buyer, credential: Credential):
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    session = db.scalar(select(ConsumerSession).where(
        ConsumerSession.token_id == token_id, ConsumerSession.user_id == user.id,
    ))
    if session is None:
        raise HTTPException(404, "登录会话不存在")
    now = datetime.now(timezone.utc)
    if session.revoked_at is None:
        session.revoked_at = now
    if db.get(ConsumerSessionRevocation, token_id) is None:
        db.add(ConsumerSessionRevocation(token_id=token_id, user_id=user.id, expires_at=session.expires_at))
    record_security_event(
        db, user.id, "session_revoked",
        f"手动下线设备会话（{session.device_label}）", request,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/consumer/security/sessions/revoke-others")
def revoke_other_sessions(request: Request, db: Db, user: Buyer, credential: Credential, response: Response):
    account = db.get(User, user.id, with_for_update=True, populate_existing=True)
    if account is None or not account.is_active:
        raise HTTPException(404, "账号不存在")
    now = datetime.now(timezone.utc)
    active_rows = db.scalars(select(ConsumerSession).where(
        ConsumerSession.user_id == account.id,
        ConsumerSession.revoked_at.is_(None),
        ConsumerSession.expires_at > now,
    )).all()
    revoked_count = 0
    for row in active_rows:
        if row.token_id != credential.token_id:
            row.revoked_at = now
            revoked_count += 1
    account.consumer_session_version += 1
    token, expires = create_consumer_token(account.id, account.consumer_session_version)
    current = db.get(ConsumerSession, credential.token_id)
    provider = current.provider if current else "wechat"
    if current and current.revoked_at is None:
        current.revoked_at = now
    record_issued_session(
        db, account, token, provider, request,
        event_type="revoke_other_sessions",
        event_detail=f"已下线其余设备会话（共 {revoked_count} 台）",
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": token, "expires_in": expires, "revoked_count": revoked_count}


@router.get("/consumer/security/events")
def list_security_events(db: Db, user: Buyer, response: Response,
                         limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(ConsumerSecurityEvent)
        .where(ConsumerSecurityEvent.user_id == user.id)
        .order_by(ConsumerSecurityEvent.created_at.desc(), ConsumerSecurityEvent.id.desc())
        .offset(offset).limit(limit + 1)
    ).all()
    return {
        "items": [{
            "id": row.id,
            "event_type": row.event_type,
            "detail": row.detail,
            "ip_hint": row.ip_hint,
            "created_at": row.created_at,
        } for row in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@router.post("/consumer/feedback", status_code=201)
def submit_feedback(payload: FeedbackIn, db: Db, user: Buyer):
    if payload.order_id is not None:
        owned = db.scalar(select(ConsumerOrder.id).where(
            ConsumerOrder.id == payload.order_id, ConsumerOrder.user_id == user.id,
        ))
        if owned is None:
            raise HTTPException(404, "关联订单不存在")
    ticket = ConsumerFeedbackTicket(
        user_id=user.id,
        category=payload.category,
        content=payload.content,
        contact=payload.contact or None,
        order_id=payload.order_id,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return _feedback_view(ticket)


@router.get("/consumer/feedback")
def my_feedback(db: Db, user: Buyer, response: Response,
                limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(ConsumerFeedbackTicket)
        .where(ConsumerFeedbackTicket.user_id == user.id)
        .order_by(ConsumerFeedbackTicket.created_at.desc(), ConsumerFeedbackTicket.id.desc())
        .offset(offset).limit(limit + 1)
    ).all()
    return {"items": [_feedback_view(row) for row in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/platform/feedback")
def platform_feedback_list(
    db: Db,
    admin: Admin,
    status: Literal["open", "replied", "closed"] | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    stmt = select(ConsumerFeedbackTicket)
    if status:
        stmt = stmt.where(ConsumerFeedbackTicket.status == status)
    rows = db.scalars(
        stmt.order_by(ConsumerFeedbackTicket.created_at.desc(), ConsumerFeedbackTicket.id.desc())
        .offset(offset).limit(limit + 1)
    ).all()
    return {"items": [_feedback_view(row) for row in rows[:limit]], "has_more": len(rows) > limit}


@router.post("/platform/feedback/{ticket_id}/reply")
def platform_reply_feedback(ticket_id: uuid.UUID, payload: FeedbackReplyIn, db: Db, admin: Admin):
    ticket = db.scalar(select(ConsumerFeedbackTicket).where(ConsumerFeedbackTicket.id == ticket_id).with_for_update())
    if ticket is None:
        raise HTTPException(404, "反馈工单不存在")
    now = datetime.now(timezone.utc)
    ticket.platform_reply = payload.reply
    ticket.replied_by = admin.id
    ticket.replied_at = now
    ticket.status = payload.status
    add_consumer_message(
        db,
        user_id=ticket.user_id,
        event_key=f"feedback:{ticket.id}:replied:{int(now.timestamp())}",
        category="system",
        title="您的反馈已回复",
        body=payload.reply[:800],
        target="/pages/support/help",
    )
    db.commit()
    db.refresh(ticket)
    return _feedback_view(ticket)
