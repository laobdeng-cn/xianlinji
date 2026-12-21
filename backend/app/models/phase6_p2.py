"""Phase 6 P2 models: Local pickup points, pickup reservations, and group procurement inquiries."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PickupPoint(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pickup_points"
    __table_args__ = (
        Index("ix_pickup_points_active_sort", "is_active", "sort_order"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    pickup_hours: Mapped[str] = mapped_column(String(120), nullable=False, server_default="每周三、周六 17:30-19:30")
    contact_name: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False, server_default="")
    note: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class PickupReservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "pickup_reservations"
    __table_args__ = (
        UniqueConstraint("pickup_code", name="uq_pickup_reservations_code"),
        CheckConstraint("quantity BETWEEN 1 AND 50", name="ck_pickup_reservations_qty"),
        CheckConstraint("unit_price_cents >= 0 AND total_cents >= 0", name="ck_pickup_reservations_amt"),
        CheckConstraint("status IN ('reserved','picked_up','cancelled','expired')", name="ck_pickup_reservations_status"),
        CheckConstraint("presale_reserved_qty >= 0", name="ck_pickup_reservations_presale_qty"),
        CheckConstraint(
            "stock_release_status IN ('not_needed','released','manual_review')",
            name="ck_pickup_reservations_release_status",
        ),
        Index("ix_pickup_reservations_user_created", "user_id", "created_at"),
        Index("ix_pickup_reservations_point_status", "pickup_point_id", "status"),
        Index("ix_pickup_reservations_status_expires", "status", "expires_at"),
        Index("ix_pickup_reservations_release_status", "stock_release_status", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    pickup_point_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("pickup_points.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    product_spec_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("product_specs.id", ondelete="RESTRICT"), nullable=True)
    product_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    presale_reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    pickup_code: Mapped[str] = mapped_column(String(24), nullable=False)
    pickup_date: Mapped[date] = mapped_column(Date, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    client_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    contact_name: Mapped[str] = mapped_column(String(64), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="reserved")
    stock_release_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_needed", server_default=text("'not_needed'"))
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GroupProcurementInquiry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "group_procurement_inquiries"
    __table_args__ = (
        CheckConstraint("expected_quantity BETWEEN 1 AND 10000", name="ck_group_inquiries_qty"),
        CheckConstraint("delivery_mode IN ('cards','pickup','delivery')", name="ck_group_inquiries_mode"),
        CheckConstraint("status IN ('pending','quoted','issued','closed')", name="ck_group_inquiries_status"),
        CheckConstraint("issued_card_count >= 0", name="ck_group_inquiries_cards"),
        Index("ix_group_inquiries_status_created", "status", "created_at"),
        Index("ix_group_inquiries_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    org_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(64), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    product_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False, server_default="")
    expected_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="20")
    budget_note: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    delivery_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="cards")
    note: Mapped[str] = mapped_column(String(300), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    admin_reply: Mapped[str] = mapped_column(String(300), nullable=False, server_default="")
    issued_batch_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    issued_card_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
