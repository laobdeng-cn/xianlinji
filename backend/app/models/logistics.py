"""First-party order fulfillment milestones. Not a courier API or live GPS tracker."""
import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LogisticsEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "logistics_events"
    __table_args__ = (Index("ix_logistics_events_order_created", "merchant_order_id", "created_at"),)
    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)


class CarrierEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "carrier_events"
    __table_args__ = (
        UniqueConstraint("merchant_order_id", "provider_event_id", name="uq_carrier_package_event"),
        Index("ix_carrier_events_latest", "merchant_order_id", "occurred_at", "id"),
    )

    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"))
    provider_event_id: Mapped[str] = mapped_column(String(128))
    event_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(200))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
