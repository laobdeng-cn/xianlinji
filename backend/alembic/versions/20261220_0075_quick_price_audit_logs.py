"""Add persistent product_quick_price_logs table for rolling 24h quick-update price cap.

Revision ID: 20261220_0075
Revises: 20261220_0074
Create Date: 2026-12-20 15:25:00
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261220_0075"
down_revision = "20261220_0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_quick_price_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("target_key", sa.String(80), nullable=False),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "spec_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("product_specs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("price_before", sa.Numeric(10, 2), nullable=False),
        sa.Column("price_after", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_product_quick_price_logs_target_created",
        "product_quick_price_logs",
        ["target_key", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_product_quick_price_logs_target_created", table_name="product_quick_price_logs")
    op.drop_table("product_quick_price_logs")
