"""Auditable after-sales requests and immutable item selections."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AfterSaleRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "after_sale_requests"
    __table_args__ = (
        UniqueConstraint("merchant_order_id", "client_request_id", name="uq_after_sale_child_request"),
        CheckConstraint("status IN ('requested','approved_pending_refund','rejected') OR "
                        "(kind = 'return_refund' AND status IN ('awaiting_return','return_in_transit','return_received'))",
                        name="ck_after_sale_status"),
        CheckConstraint("kind IN ('refund_only','return_refund')", name="ck_after_sale_kind"),
        CheckConstraint("requested_amount > 0", name="ck_after_sale_amount"),
        CheckConstraint("points_return >= 0", name="ck_after_sale_requests_points_return"),
        Index("ix_after_sales_consumer_created", "consumer_user_id", "created_at"),
        Index("ix_after_sale_requests_child_created", "merchant_order_id", "created_at"),
    )
    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    client_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    consumer_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    requested_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    points_return: Mapped[int] = mapped_column(server_default="0")
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="refund_only")
    return_address: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    return_carrier: Mapped[str | None] = mapped_column(String(50))
    return_tracking_number: Mapped[str | None] = mapped_column(String(50))
    return_tracking_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="requested")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    review_note: Mapped[str | None] = mapped_column(String(500))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AfterSaleItem(Base):
    __tablename__ = "after_sale_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_after_sale_item_quantity"),
        CheckConstraint("amount >= 0", name="ck_after_sale_item_amount"),
        Index("ix_after_sale_items_order_item", "order_item_id"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), primary_key=True)
    order_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)


class AfterSaleEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "after_sale_events"
    __table_args__ = (Index("ix_after_sale_events_request", "request_id", "created_at"),)
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))


class AfterSaleReturnEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "after_sale_return_events"
    __table_args__ = (
        UniqueConstraint("request_id", "provider_event_id", name="uq_after_sale_return_event"),
        Index("ix_after_sale_return_events_request", "request_id", "occurred_at"),
    )
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
