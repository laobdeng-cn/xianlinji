"""Consumer delivery addresses (private per account)."""

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ConsumerAddress(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "consumer_addresses"
    __table_args__ = (
        CheckConstraint("char_length(recipient_name) BETWEEN 1 AND 80", name="ck_addresses_recipient"),
        Index("ix_consumer_addresses_user_created", "user_id", "created_at"),
        Index("uq_consumer_one_default_address", "user_id", unique=True, postgresql_where=text("is_default = true")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(80), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    province: Mapped[str] = mapped_column(String(80), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    district: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str] = mapped_column(String(255), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
