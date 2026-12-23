"""Phase 4 P0 models: social gifting orders (送给好友) and seasonal pre-sale reminders."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PresaleReminder(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "presale_reminders"
    __table_args__ = (
        UniqueConstraint("user_id", "product_id", name="uq_presale_reminders_user_product"),
        Index("ix_presale_reminders_product_id", "product_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class GiftOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "gift_orders"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_gift_orders_quantity"),
        CheckConstraint("unit_price_cents >= 0 AND total_cents >= 0", name="ck_gift_orders_amounts"),
        CheckConstraint("status IN ('pending_claim', 'claimed', 'expired', 'cancelled')", name="ck_gift_orders_status"),
        Index("ix_gift_orders_sender_created", "sender_user_id", "created_at"),
        Index("ix_gift_orders_claimer_created", "claimed_by_user_id", "created_at"),
    )

    gift_code: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    sender_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
    )
    sender_name: Mapped[str] = mapped_column(String(64), nullable=False)
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False,
    )
    product_spec_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_specs.id", ondelete="SET NULL"), nullable=True,
    )
    product_name: Mapped[str] = mapped_column(String(150), nullable=False)
    spec_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    presale_reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    blessing_text: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("'山野好味，与君同享'"))
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'pending_claim'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recipient_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recipient_province: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_district: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_address_line: Mapped[str | None] = mapped_column(String(255), nullable=True)
    membership_auto_granted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
