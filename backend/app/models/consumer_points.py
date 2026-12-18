from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PointGrant(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_point_grants"
    __table_args__ = (
        Index("ix_point_grants_owner_expiry", "user_id", "expires_at"),
        CheckConstraint("issued >= 0 AND reversed >= 0 AND reversed <= issued", name="ck_point_grant_amounts"),
        Index(
            "uq_point_grants_source_ref",
            "user_id",
            "source_kind",
            "source_ref_id",
            unique=True,
            postgresql_where=text("source_ref_id IS NOT NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    merchant_order_id: Mapped[UUID | None] = mapped_column(ForeignKey("merchant_orders.id", ondelete="RESTRICT"), unique=True, nullable=True)
    source_kind: Mapped[str] = mapped_column(String(24), nullable=False, server_default="order")
    source_ref_id: Mapped[UUID | None] = mapped_column(nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    issued: Mapped[int] = mapped_column()
    reversed: Mapped[int] = mapped_column()
    forfeited: Mapped[int] = mapped_column()
    remaining: Mapped[int] = mapped_column()


class PointUse(Base):
    __tablename__ = "consumer_point_uses"
    __table_args__ = (CheckConstraint("quantity > 0 AND returned BETWEEN 0 AND quantity", name="ck_point_use_amounts"),)

    order_id: Mapped[UUID] = mapped_column(ForeignKey("consumer_orders.id", ondelete="RESTRICT"), primary_key=True)
    grant_id: Mapped[UUID] = mapped_column(ForeignKey("consumer_point_grants.id", ondelete="RESTRICT"), primary_key=True)
    quantity: Mapped[int] = mapped_column()
    returned: Mapped[int] = mapped_column()


class PointEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "consumer_point_events"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "reference_id", name="uq_point_event_reference"),
        Index("ix_point_events_owner_created", "user_id", "created_at", "id"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(24))
    reference_id: Mapped[UUID] = mapped_column()
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("consumer_orders.id", ondelete="RESTRICT"))
    delta: Mapped[int] = mapped_column()
