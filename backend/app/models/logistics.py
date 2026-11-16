"""First-party order fulfillment milestones. Not a courier API or live GPS tracker."""
import uuid
from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LogisticsEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "logistics_events"
    __table_args__ = (Index("ix_logistics_events_order_created", "merchant_order_id", "created_at"),)
    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
