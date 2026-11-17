"""Append-only audit of scheduled order expiry / signed provider reconciliation."""
import uuid
from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class OrderExpiryEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "order_expiry_events"
    __table_args__ = (
        Index("ix_order_expiry_events_order_created", "consumer_order_id", "created_at"),
    )
    consumer_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False,
    )
    remote_state: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    exception_code: Mapped[str | None] = mapped_column(String(120))
