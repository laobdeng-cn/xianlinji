"""Business account associated with a registered user."""

import uuid

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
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
