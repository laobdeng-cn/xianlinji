"""Append-only worker audit events for reliable overdue-order processing.

Revision ID: 20261117_0008
Revises: 20261116_0007
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261117_0008"
down_revision = "20261116_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_expiry_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("consumer_order_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("remote_state", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(40), nullable=False),
        sa.Column("exception_code", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_order_expiry_events_order_created",
                    "order_expiry_events", ["consumer_order_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_order_expiry_events_order_created", table_name="order_expiry_events")
    op.drop_table("order_expiry_events")
