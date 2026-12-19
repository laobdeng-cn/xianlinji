"""Business account associated with a registered user."""

import uuid

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from datetime import datetime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Merchant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "merchants"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'suspended')",
            name="ck_merchants_status",
        ),
        CheckConstraint(
            "qualification_status IN ('unverified', 'pending', 'approved', 'rejected')",
            name="ck_merchants_qualification_status",
        ),
        Index("ix_merchants_owner_user_id", "owner_user_id"),
        Index("uq_merchants_consumer_onboarding_owner", "owner_user_id", unique=True,
              postgresql_where=text("consumer_onboarding"), sqlite_where=text("consumer_onboarding")),
    )

    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    business_name: Mapped[str] = mapped_column(String(150), nullable=False)
    contact_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    qualification_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unverified")
    qualification_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumer_onboarding: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class MerchantStaffBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Links a consumer/WeChat user to an approved merchant with an explicit workspace role."""

    __tablename__ = "merchant_staff_bindings"
    __table_args__ = (
        UniqueConstraint("merchant_id", "user_id", name="uq_merchant_staff_member"),
        CheckConstraint("role IN ('owner', 'host', 'verifier')", name="ck_merchant_staff_role"),
        Index("ix_merchant_staff_user_active", "user_id", "is_active"),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default="owner")
    label: Mapped[str] = mapped_column(String(64), nullable=False, server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class MerchantStaffInvite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One-time 24h staff invite code (STF-XXXXXX) issued by a merchant owner."""

    __tablename__ = "merchant_staff_invites"
    __table_args__ = (
        UniqueConstraint("code", name="uq_merchant_staff_invite_code"),
        CheckConstraint("role IN ('host','verifier')", name="ck_merchant_staff_invite_role"),
        Index("ix_merchant_staff_invites_merchant", "merchant_id", "created_at"),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(String(100), nullable=False, server_default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    used_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MerchantOnboardingInvite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Directed platform invite code (MCH-XXXXXX) unlocking private mobile farmer onboarding."""

    __tablename__ = "merchant_onboarding_invites"
    __table_args__ = (
        UniqueConstraint("code", name="uq_merchant_onboarding_invite_code"),
        CheckConstraint("max_uses >= 1 AND used_count >= 0 AND used_count <= max_uses", name="ck_merchant_onboarding_invite_uses"),
    )

    code: Mapped[str] = mapped_column(String(24), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )


class MerchantAlertPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user mobile notification toggles and WeChat subscribe quota for a merchant workspace."""

    __tablename__ = "merchant_alert_preferences"
    __table_args__ = (
        UniqueConstraint("merchant_id", "user_id", name="uq_merchant_alert_pref_merchant_user"),
        CheckConstraint("subscribe_quota >= 0", name="ck_merchant_alert_subscribe_quota"),
        Index("ix_merchant_alert_prefs_merchant", "merchant_id"),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    notify_new_order: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    notify_pickup_order: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    notify_after_sale: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    notify_low_stock: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    subscribe_quota: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
