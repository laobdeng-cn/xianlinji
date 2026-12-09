"""Consumer session revocations, active device sessions, security logs, consent receipts, and feedback tickets."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import UUIDPrimaryKeyMixin


class ConsumerSessionRevocation(Base):
    __tablename__ = "consumer_session_revocations"
    __table_args__ = (Index("ix_consumer_session_revocations_expires", "expires_at"),)

    token_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerSession(Base):
    __tablename__ = "consumer_sessions"
    __table_args__ = (
        CheckConstraint("provider IN ('wechat','phone','dev','preview')", name="ck_consumer_sessions_provider"),
        Index("ix_consumer_sessions_user_created", "user_id", "created_at"),
        Index("ix_consumer_sessions_expires", "expires_at"),
    )

    token_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    device_label: Mapped[str] = mapped_column(String(120), nullable=False, server_default="微信小程序")
    ip_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    session_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConsumerSecurityEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_security_events"
    __table_args__ = (
        Index("ix_consumer_security_events_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[str] = mapped_column(String(200), nullable=False)
    ip_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerFeedbackTicket(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_feedback_tickets"
    __table_args__ = (
        CheckConstraint(
            "category IN ('order','delivery','after_sale','invoice','account','suggestion','other')",
            name="ck_consumer_feedback_category",
        ),
        CheckConstraint("status IN ('open','replied','closed')", name="ck_consumer_feedback_status"),
        Index("ix_consumer_feedback_user_created", "user_id", "created_at"),
        Index("ix_consumer_feedback_status_created", "status", "created_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str] = mapped_column(String(1000), nullable=False)
    contact: Mapped[str | None] = mapped_column(String(64), nullable=True)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("consumer_orders.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    platform_reply: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    replied_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsumerPolicyDocument(Base):
    __tablename__ = "consumer_policy_documents"
    __table_args__ = (
        CheckConstraint("kind IN ('terms','privacy')", name="ck_consumer_policy_kind"),
        UniqueConstraint("kind", "effective_at", name="uq_consumer_policy_effective_at"),
    )

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConsumerPolicyConsent(Base):
    __tablename__ = "consumer_policy_consents"
    __table_args__ = (
        ForeignKeyConstraint(["kind", "version"], ["consumer_policy_documents.kind", "consumer_policy_documents.version"],
                             name="fk_consumer_policy_consent_document"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
