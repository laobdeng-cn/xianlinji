"""Phase 5 P1 models: stored-value wallet, seasonal subscriptions, and corporate redemption cards."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class StoredValueTier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stored_value_tiers"
    __table_args__ = (
        CheckConstraint("pay_cents > 0 AND bonus_cents >= 0", name="ck_stored_value_tiers_amounts"),
    )

    title: Mapped[str] = mapped_column(String(80), nullable=False)
    pay_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    bonus_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    perk_note: Mapped[str] = mapped_column(String(160), nullable=False, server_default=text("''"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class ConsumerWalletAccount(Base):
    __tablename__ = "consumer_wallet_accounts"
    __table_args__ = (
        CheckConstraint("balance_cents >= 0 AND principal_cents >= 0 AND bonus_cents >= 0", name="ck_wallet_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
    )
    balance_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    principal_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    bonus_cents: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )


class ConsumerWalletLedger(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "consumer_wallet_ledger"
    __table_args__ = (
        CheckConstraint("kind IN ('topup', 'topup_bonus', 'consume', 'refund', 'admin_adjust')", name="ck_wallet_ledger_kind"),
        Index("ix_wallet_ledger_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    delta_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    note: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class SubscriptionPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "subscription_plans"
    __table_args__ = (
        CheckConstraint("cadence_days >= 1 AND total_cycles >= 1 AND price_cents > 0", name="ck_sub_plans_valid"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True,
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    subtitle: Mapped[str] = mapped_column(String(180), nullable=False, server_default=text("''"))
    cadence_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("7"))
    total_cycles: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("4"))
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_desc: Mapped[str] = mapped_column(String(120), nullable=False, server_default=text("''"))
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class ConsumerSubscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "consumer_subscriptions"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'paused', 'completed', 'cancelled')", name="ck_consumer_subs_status"),
        Index("ix_consumer_subs_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False,
    )
    plan_title: Mapped[str] = mapped_column(String(100), nullable=False)
    cadence_days: Mapped[int] = mapped_column(Integer, nullable=False)
    total_cycles: Mapped[int] = mapped_column(Integer, nullable=False)
    delivered_cycles: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    skipped_cycles: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    paid_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'active'"))
    next_delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    recipient_address: Mapped[str] = mapped_column(String(255), nullable=False)
    client_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class RedemptionCard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "redemption_cards"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_redemption_cards_qty"),
        CheckConstraint("status IN ('unused', 'redeemed', 'voided')", name="ck_redemption_cards_status"),
        Index("ix_redemption_cards_batch", "batch_name", "status"),
    )

    batch_name: Mapped[str] = mapped_column(String(100), nullable=False)
    card_code: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False,
    )
    product_spec_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_specs.id", ondelete="RESTRICT"), nullable=True,
    )
    product_name: Mapped[str] = mapped_column(String(150), nullable=False)
    spec_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    presale_reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'unused'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    redeemed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recipient_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recipient_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    membership_auto_granted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
