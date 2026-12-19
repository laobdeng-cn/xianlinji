"""Phase M3: merchant staff invites, directed merchant onboarding invites, and merchant alert preferences.

Revision ID: 20261219_0073
Revises: 20261219_0072
Create Date: 2026-12-19 16:05:00
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0073"
down_revision = "20261219_0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "merchant_staff_invites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "merchant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("merchants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("code", sa.String(24), nullable=False),
        sa.Column("note", sa.String(100), nullable=False, server_default=""),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "used_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("code", name="uq_merchant_staff_invite_code"),
        sa.CheckConstraint("role IN ('host','verifier')", name="ck_merchant_staff_invite_role"),
    )
    op.create_index("ix_merchant_staff_invites_merchant", "merchant_staff_invites", ["merchant_id", "created_at"])

    op.create_table(
        "merchant_onboarding_invites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(24), nullable=False),
        sa.Column("label", sa.String(120), nullable=False, server_default=""),
        sa.Column("max_uses", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("code", name="uq_merchant_onboarding_invite_code"),
        sa.CheckConstraint("max_uses >= 1 AND used_count >= 0 AND used_count <= max_uses", name="ck_merchant_onboarding_invite_uses"),
    )

    op.create_table(
        "merchant_alert_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "merchant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("merchants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("notify_new_order", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_pickup_order", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_after_sale", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_low_stock", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("subscribe_quota", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("merchant_id", "user_id", name="uq_merchant_alert_pref_merchant_user"),
        sa.CheckConstraint("subscribe_quota >= 0", name="ck_merchant_alert_subscribe_quota"),
    )
    op.create_index("ix_merchant_alert_prefs_merchant", "merchant_alert_preferences", ["merchant_id"])


def downgrade() -> None:
    op.drop_index("ix_merchant_alert_prefs_merchant", table_name="merchant_alert_preferences")
    op.drop_table("merchant_alert_preferences")
    op.drop_table("merchant_onboarding_invites")
    op.drop_index("ix_merchant_staff_invites_merchant", table_name="merchant_staff_invites")
    op.drop_table("merchant_staff_invites")
