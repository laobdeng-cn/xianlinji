"""Minimal audit of verified WeChat payment notifications (no PII or raw payloads)."""
import uuid
from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

class PaymentNotification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payment_notifications"
    __table_args__ = (UniqueConstraint("event_id", name="uq_payment_notification_event_id"),)
    event_id: Mapped[str] = mapped_column(String(100), nullable=False)
    consumer_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    transaction_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
