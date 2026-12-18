"""Inbox messages and their independent per-consumer read state."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class ConsumerMessage(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_messages"
    __table_args__ = (
        Index("ix_consumer_message_inbox", "user_id", "created_at", "id"),
        CheckConstraint("category IN ('order','offers','live','system')", name="ck_consumer_message_category"),
    )
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    event_key: Mapped[str] = mapped_column(String(140), unique=True)
    category: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(90))
    body: Mapped[str] = mapped_column(String(800))
    target: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerMessageRead(Base):
    __tablename__ = "consumer_message_reads"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[UUID] = mapped_column(ForeignKey("consumer_messages.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerMessagePreference(Base):
    __tablename__ = "consumer_message_preferences"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    order: Mapped[bool] = mapped_column(Boolean, server_default=true())
    offers: Mapped[bool] = mapped_column(Boolean, server_default=true())
    live: Mapped[bool] = mapped_column(Boolean, server_default=true())
    system: Mapped[bool] = mapped_column(Boolean, server_default=true())


class LiveNotificationJob(Base):
    """Durable cursor for one public start event. Deleted on completion."""
    __tablename__ = "live_notification_jobs"
    session_id: Mapped[UUID] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True)
    store_name: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(20))
    last_user_id: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WechatSubscribeAuthorization(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_subscribe_authorizations"
    __table_args__ = (
        UniqueConstraint("user_id", "scene", "template_id", name="uq_wx_subscribe_user_scene_tpl"),
        CheckConstraint("scene IN ('order_shipped','refund_updated','live_started')", name="ck_wx_subscribe_scene"),
        CheckConstraint("remaining_count >= 0", name="ck_wx_subscribe_remaining"),
        Index("ix_wx_subscribe_auth_user_scene", "user_id", "scene"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    template_id: Mapped[str] = mapped_column(String(128), nullable=False)
    remaining_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WechatSubscribeDelivery(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "wechat_subscribe_deliveries"
    __table_args__ = (
        CheckConstraint("scene IN ('order_shipped','refund_updated','live_started')", name="ck_wx_subscribe_delivery_scene"),
        CheckConstraint("status IN ('queued','sent','failed','skipped_unconfigured','unconfirmed')", name="ck_wx_subscribe_delivery_status"),
        Index("ix_wx_subscribe_deliveries_status_created", "status", "created_at"),
    )
    event_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    template_id: Mapped[str] = mapped_column(String(128), nullable=False)
    page: Mapped[str] = mapped_column(String(300), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
