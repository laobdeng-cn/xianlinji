"""Phase 7: indexes for bounded admin-only reporting queries.

Revision ID: 20261117_0010
Revises: 20261117_0009
"""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0010"
down_revision = "20261117_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_phase7_paid_order_time", "consumer_orders", ["paid_at"],
        postgresql_where=sa.text("status = 'paid' AND paid_at IS NOT NULL"),
    )
    op.create_index(
        "ix_phase7_verified_refund_time", "refund_records", ["verified_at"],
        postgresql_where=sa.text("state = 'succeeded' AND verified_at IS NOT NULL"),
    )
    op.create_index("ix_phase7_after_sale_created", "after_sale_requests", ["created_at"])
    op.create_index(
        "ix_phase7_sellable_stock", "products", ["stock_quantity"],
        postgresql_where=sa.text(
            "deleted_at IS NULL AND status = 'on_sale' AND review_status = 'approved'"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_phase7_sellable_stock", table_name="products")
    op.drop_index("ix_phase7_after_sale_created", table_name="after_sale_requests")
    op.drop_index("ix_phase7_verified_refund_time", table_name="refund_records")
    op.drop_index("ix_phase7_paid_order_time", table_name="consumer_orders")
