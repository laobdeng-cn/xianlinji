"""Add merchant_staff_bindings table for WeChat consumer-to-merchant binding and future staff roles."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0072"
down_revision = "20261219_0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "merchant_staff_bindings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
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
        sa.Column("role", sa.String(length=20), nullable=False, server_default="owner"),
        sa.Column("label", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("merchant_id", "user_id", name="uq_merchant_staff_member"),
        sa.CheckConstraint("role IN ('owner', 'host', 'verifier')", name="ck_merchant_staff_role"),
    )
    op.create_index("ix_merchant_staff_user_active", "merchant_staff_bindings", ["user_id", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_merchant_staff_user_active", table_name="merchant_staff_bindings")
    op.drop_table("merchant_staff_bindings")
