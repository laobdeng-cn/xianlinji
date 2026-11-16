"""Immutable checkout snapshots, per-store fulfillment orders and order lines."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ConsumerOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "consumer_orders"
    __table_args__ = (
        UniqueConstraint("user_id", "client_request_id", name="uq_consumer_order_idempotency"),
        CheckConstraint("status IN ('pending_payment','cancelled','expired','paid')", name="ck_consumer_order_status"),
        CheckConstraint("total_amount >= 0", name="ck_consumer_order_total"),
        Index("ix_consumer_orders_user_created", "user_id", "created_at"),
        Index("ix_consumer_orders_status_expires", "status", "expires_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    client_request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending_payment")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_initiated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wx_transaction_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    payment_exception: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Snapshots prevent later address changes from mutating an order.
    recipient_name: Mapped[str] = mapped_column(String(80), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    province: Mapped[str] = mapped_column(String(80), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    district: Mapped[str] = mapped_column(String(80), nullable=False)
    address_detail: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class MerchantOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "merchant_orders"
    __table_args__ = (
        UniqueConstraint("consumer_order_id", "store_id", name="uq_merchant_order_parent_store"),
        CheckConstraint("status IN ('pending_payment','cancelled','expired','awaiting_fulfillment','shipped','completed')", name="ck_merchant_order_status"),
        CheckConstraint("subtotal_amount >= 0", name="ck_merchant_order_subtotal"),
        Index("ix_merchant_orders_store_created", "store_id", "created_at"),
    )

    consumer_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False)
    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False)
    store_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="pending_payment")
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    shipping_carrier: Mapped[str | None] = mapped_column(String(80), nullable=True)
    shipping_tracking: Mapped[str | None] = mapped_column(String(100), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OrderItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("merchant_order_id", "product_id", name="uq_order_item_product"),
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_quantity"),
        CheckConstraint("unit_price >= 0 AND line_total >= 0", name="ck_order_item_price"),
        Index("ix_order_items_product", "product_id"),
    )

    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    product_sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
