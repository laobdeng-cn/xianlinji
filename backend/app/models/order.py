"""Immutable checkout snapshots, per-store fulfillment orders and order lines."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, false, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.delivery import DeliverySlot
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ConsumerOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "consumer_orders"
    __table_args__ = (
        UniqueConstraint("user_id", "client_request_id", name="uq_consumer_order_idempotency"),
        CheckConstraint("status IN ('pending_payment','cancelled','expired','paid')", name="ck_consumer_order_status"),
        CheckConstraint("total_amount >= 0", name="ck_consumer_order_total"),
        CheckConstraint("points_applied >= 0", name="ck_consumer_orders_points_applied"),
        CheckConstraint("coupon_discount >= 0", name="ck_consumer_orders_coupon_discount"),
        CheckConstraint(
            "wallet_applied_cents >= 0 AND wallet_principal_cents >= 0 AND wallet_bonus_cents >= 0 "
            "AND wallet_refunded_cents >= 0 AND wallet_principal_cents + wallet_bonus_cents = wallet_applied_cents "
            "AND wallet_refunded_cents <= wallet_applied_cents",
            name="ck_consumer_orders_wallet_applied",
        ),
        CheckConstraint("fulfillment_mode IN ('delivery','pickup')", name="ck_consumer_orders_fulfillment_mode"),
        Index("ix_consumer_orders_user_created", "user_id", "created_at"),
        Index("ix_consumer_orders_status_expires", "status", "expires_at"),
        Index("ix_consumer_orders_wechat_paid", "wx_pay_mchid", "wx_pay_appid", "wx_paid_at"),
        Index("uq_consumer_orders_pickup_code", "pickup_code", unique=True, postgresql_where=text("pickup_code IS NOT NULL")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    client_request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending_payment")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    points_applied: Mapped[int] = mapped_column(server_default="0")
    coupon_discount: Mapped[int] = mapped_column(server_default="0")
    wallet_applied_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    wallet_principal_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    wallet_bonus_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    wallet_refunded_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    fulfillment_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="delivery")
    pickup_point_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pickup_points.id", ondelete="SET NULL", name="fk_consumer_orders_pickup_point"), nullable=True,
    )
    pickup_point_name_snapshot: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pickup_point_address_snapshot: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pickup_hours_snapshot: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pickup_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    pickup_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    point_earning_eligible: Mapped[bool] = mapped_column(server_default=false())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_initiated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wx_transaction_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    wx_pay_mchid: Mapped[str | None] = mapped_column(String(32))
    wx_pay_appid: Mapped[str | None] = mapped_column(String(64))
    wx_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
        CheckConstraint("points_discount >= 0", name="ck_merchant_orders_points_discount"),
        CheckConstraint("coupon_discount >= 0", name="ck_merchant_orders_coupon_discount"),
        Index("ix_merchant_orders_store_created", "store_id", "created_at"),
        Index("ix_merchant_orders_consumer_created", "consumer_order_id", "created_at"),
        Index("ix_merchant_orders_delivery_slot", "delivery_slot_id"),
        CheckConstraint("delivery_fee >= 0", name="ck_merchant_order_delivery_fee"),
    )

    consumer_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False)
    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False)
    store_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="pending_payment")
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    points_discount: Mapped[int] = mapped_column(server_default="0")
    coupon_discount: Mapped[int] = mapped_column(server_default="0")
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, server_default="0")
    delivery_slot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("delivery_slots.id", name="fk_merchant_orders_delivery_slot"),
    )
    delivery_slot: Mapped[DeliverySlot | None] = relationship(lazy="selectin")
    shipping_carrier: Mapped[str | None] = mapped_column(String(80), nullable=True)
    shipping_provider_code: Mapped[str | None] = mapped_column(String(128))
    shipping_tracking: Mapped[str | None] = mapped_column(String(100), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tracking_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipment_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_extended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def charge_amount(self) -> Decimal:
        return self.subtotal_amount + (self.delivery_fee or Decimal("0.00"))


class OrderItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_quantity"),
        CheckConstraint("unit_price >= 0 AND line_total >= 0", name="ck_order_item_price"),
        CheckConstraint("points_discount >= 0", name="ck_order_items_points_discount"),
        CheckConstraint("coupon_discount >= 0", name="ck_order_items_coupon_discount"),
        CheckConstraint("shipped_quantity BETWEEN 0 AND quantity", name="ck_order_item_shipped_quantity"),
        CheckConstraint("presale_reserved_qty >= 0", name="ck_order_item_presale_reserved_qty"),
        Index("ix_order_items_product", "product_id"),
        Index("ix_order_items_merchant_order", "merchant_order_id"),
        Index("ix_order_items_live_session", "live_session_id", postgresql_where=text("live_session_id IS NOT NULL")),
    )

    merchant_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    spec_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("product_specs.id", ondelete="RESTRICT"), nullable=True)
    spec_label_snapshot: Mapped[str | None] = mapped_column(String(60), nullable=True)
    live_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("live_sessions.id", name="fk_order_items_live_session", ondelete="RESTRICT"),
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    product_sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    points_discount: Mapped[int] = mapped_column(server_default="0")
    coupon_discount: Mapped[int] = mapped_column(server_default="0")
    shipped_quantity: Mapped[int | None] = mapped_column(Integer)
    presale_reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
