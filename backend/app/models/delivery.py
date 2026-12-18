"""Merchant-configured delivery coverage and dated booking slots."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class DeliveryRule(TimestampMixin, Base):
    __tablename__ = "delivery_rules"
    __table_args__ = (
        CheckConstraint("fee >= 0", name="ck_delivery_rule_fee"),
        CheckConstraint("free_shipping_threshold IS NULL OR free_shipping_threshold >= 0", name="ck_delivery_rule_free_threshold"),
        CheckConstraint("express_fee >= 0 AND (express_free_threshold IS NULL OR express_free_threshold >= 0)", name="ck_delivery_rule_express_fee"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    province: Mapped[str] = mapped_column(String(80), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    districts: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    free_shipping_threshold: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    express_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    express_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, server_default="0.00")
    express_free_threshold: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)


class DeliverySlot(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "delivery_slots"
    __table_args__ = (
        UniqueConstraint("store_id", "starts_at", name="uq_delivery_slot_store_start"),
        CheckConstraint("ends_at > starts_at AND capacity > 0", name="ck_delivery_slot_window_capacity"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("delivery_rules.store_id"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
