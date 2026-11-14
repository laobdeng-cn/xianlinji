"""Formal merchant qualification submissions, documents and platform reviewers.

Revision ID: 20261114_0003
Revises: 20261114_0002
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261114_0003"
down_revision: str | None = "20261114_0002"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_platform_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("merchants", sa.Column("qualification_status", sa.String(20), server_default="unverified", nullable=False))
    op.add_column("merchants", sa.Column("qualification_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("ck_merchants_qualification_status", "merchants", "qualification_status IN ('unverified', 'pending', 'approved', 'rejected')")
    op.create_table(
        "qualification_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("merchant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("merchants.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("entity_type", sa.String(20), nullable=False),
        sa.Column("legal_name", sa.String(150), nullable=False),
        sa.Column("registration_number", sa.String(40), nullable=True),
        sa.Column("contact_name", sa.String(80), nullable=False),
        sa.Column("contact_phone", sa.String(32), nullable=False),
        sa.Column("business_address", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("entity_type IN ('company', 'sole_proprietor', 'farmer')", name="ck_qualification_entity_type"),
        sa.CheckConstraint("status IN ('draft', 'submitted', 'approved', 'rejected')", name="ck_qualification_application_status"),
    )
    op.create_index("ix_qualification_merchant_created", "qualification_applications", ["merchant_id", "created_at"])
    op.create_index("ix_qualification_status_submitted", "qualification_applications", ["status", "submitted_at"])
    op.create_table(
        "qualification_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("qualification_applications.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_type", sa.String(30), nullable=False),
        sa.Column("storage_key", sa.String(100), nullable=False, unique=True),
        sa.Column("original_filename", sa.String(120), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.CheckConstraint("document_type IN ('business_license', 'agriculture_proof', 'identity_proof')", name="ck_qualification_document_type"),
        sa.UniqueConstraint("application_id", "document_type", name="uq_qualification_application_document_type"),
    )


def downgrade() -> None:
    op.drop_table("qualification_documents")
    op.drop_index("ix_qualification_status_submitted", table_name="qualification_applications")
    op.drop_index("ix_qualification_merchant_created", table_name="qualification_applications")
    op.drop_table("qualification_applications")
    op.drop_constraint("ck_merchants_qualification_status", "merchants", type_="check")
    op.drop_column("merchants", "qualification_verified_at")
    op.drop_column("merchants", "qualification_status")
    op.drop_column("users", "is_platform_admin")
