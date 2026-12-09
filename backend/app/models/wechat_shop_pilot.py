"""Versioned platform decisions for the single public WeChat Shop pilot."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WechatShopPilotEvent(Base):
    __tablename__ = "wechat_shop_pilot_events"
    __table_args__ = (
        CheckConstraint("state IN ('preview','open','paused')", name="ck_wechat_shop_pilot_state"),
        Index("ix_wechat_shop_pilot_session", "session_id"),
    )

    revision: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    state: Mapped[str] = mapped_column(String(12))
    store_id: Mapped[UUID | None] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"))
    session_id: Mapped[UUID | None] = mapped_column(ForeignKey("live_sessions.id", ondelete="SET NULL"))
    store_name: Mapped[str] = mapped_column(String(160))
    session_title: Mapped[str] = mapped_column(String(100))
    day: Mapped[date] = mapped_column(Date)
    exposure: Mapped[dict] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
