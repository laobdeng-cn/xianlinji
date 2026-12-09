"""Consumer access to account membership and current eligibility."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.consumer_auth import get_current_consumer
from app.db.session import get_db
from app.models.consumer_membership import ConsumerMembership
from app.models.consumer_points import PointEvent, PointGrant
from app.models.user import User
from app.services.consumer_points import POINTS_PER_YUAN, expire_points, lock_wallet, point_balance

router = APIRouter(prefix="/consumer/membership", tags=["消费者会员"])
Db = Annotated[Session, Depends(get_db)]
Auth = Annotated[User, Depends(get_current_consumer)]


class MembershipOut(BaseModel):
    status: Literal["inactive", "active", "expired"]
    activated_at: datetime | None
    expires_at: datetime | None
    can_activate: bool
    term_days: int
    points_enabled: bool


def view(row: ConsumerMembership | None, now: datetime):
    settings = get_settings()
    status = "inactive" if row is None else "active" if row.expires_at > now else "expired"
    return {"status": status, "activated_at": row.activated_at if row else None, "expires_at": row.expires_at if row else None,
            "can_activate": settings.consumer_membership_open_enabled and status != "active",
            "term_days": settings.consumer_membership_days, "points_enabled": settings.consumer_points_enabled}


@router.get("", response_model=MembershipOut)
def membership(db: Db, user: Auth, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return view(db.get(ConsumerMembership, user.id), datetime.now(timezone.utc))


@router.post("/activate", response_model=MembershipOut)
def activate(db: Db, user: Auth):
    lock_wallet(db, user.id)
    now = datetime.now(timezone.utc)
    row = db.get(ConsumerMembership, user.id)
    if row and row.expires_at > now:
        return view(row, now)
    settings = get_settings()
    if not settings.consumer_membership_open_enabled:
        raise HTTPException(409, "当前暂未开放会员开通")
    if row is None:
        row = ConsumerMembership(user_id=user.id)
        db.add(row)
    row.activated_at = now
    row.expires_at = now + timedelta(days=settings.consumer_membership_days)
    db.commit()
    return view(row, now)


class PointEventOut(BaseModel):
    id: UUID
    kind: str
    order_id: UUID | None
    delta: int
    created_at: datetime


class PointsOut(BaseModel):
    enabled: bool
    balance: int
    points_per_yuan: int
    expiry_days: int
    order_cap: int
    next_expiry: datetime | None
    items: list[PointEventOut]
    has_more: bool


@router.get("/points", response_model=PointsOut)
def points(db: Db, user: Auth, response: Response, offset: int = Query(default=0, ge=0)):
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    lock_wallet(db, user.id)
    expire_points(db, user.id, now)
    db.flush()
    balance = point_balance(db, user.id, now)
    expiration = db.scalar(select(PointGrant.expires_at).where(PointGrant.user_id == user.id,
                           PointGrant.remaining > 0, PointGrant.expires_at > now).order_by(PointGrant.expires_at).limit(1))
    items = db.scalars(select(PointEvent).where(PointEvent.user_id == user.id)
                       .order_by(PointEvent.created_at.desc(), PointEvent.id.desc()).offset(offset).limit(21)).all()
    settings = get_settings()
    result = {"enabled": settings.consumer_points_enabled, "balance": balance, "points_per_yuan": POINTS_PER_YUAN,
              "expiry_days": settings.consumer_points_expiry_days, "order_cap": settings.consumer_points_order_cap,
              "next_expiry": expiration, "items": [PointEventOut.model_validate(row, from_attributes=True) for row in items[:20]],
              "has_more": len(items) > 20}
    db.commit()
    return result
