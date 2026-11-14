"""Immutable submitted business qualification applications and private evidence."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class QualificationApplication(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "qualification_applications"
    __table_args__ = (
        CheckConstraint("entity_type IN ('company', 'sole_proprietor', 'farmer')", name="ck_qualification_entity_type"),
        CheckConstraint("status IN ('draft', 'submitted', 'approved', 'rejected')", name="ck_qualification_application_status"),
        Index("ix_qualification_merchant_created", "merchant_id", "created_at"),
        Index("ix_qualification_status_submitted", "status", "submitted_at"),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(150), nullable=False)
    registration_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contact_name: Mapped[str] = mapped_column(String(80), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    business_address: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class QualificationDocument(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "qualification_documents"
    __table_args__ = (
        CheckConstraint("document_type IN ('business_license', 'agriculture_proof', 'identity_proof')", name="ck_qualification_document_type"),
        UniqueConstraint("application_id", "document_type", name="uq_qualification_application_document_type"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("qualification_applications.id", ondelete="RESTRICT"), nullable=False)
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(120), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
