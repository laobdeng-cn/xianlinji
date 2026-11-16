"""Auditable full-store-order after-sales requests. Approval is NOT a refund."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AfterSaleRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "after_sale_requests"
    __table_args__ = (
        UniqueConstraint("merchant_order_id", name="uq_after_sale_merchant_order"),
        CheckConstraint("status IN ('requested','approved_pending_refund','rejected')", name="ck_after_sale_status"),
        CheckConstraint("requested_amount > 0", name="ck_after_sale_amount"),
        Index("ix_after_sales_consumer_created", "consumer_user_id", "created_at"),
    )
    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    consumer_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    requested_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="requested")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    review_note: Mapped[str | None] = mapped_column(String(500))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Intentionally no refund_success flag: provider refund confirmation isn't implemented.


class AfterSaleEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "after_sale_events"
    __table_args__ = (Index("ix_after_sale_events_request", "request_id", "created_at"),)
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
