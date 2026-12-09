"""Add hot-path composite and cleanup indexes for orders, after-sales, and sessions."""

from alembic import op

revision = "20261207_0059"
down_revision = "20261207_0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_merchant_orders_consumer_created", "merchant_orders", ["consumer_order_id", "created_at"])
    op.create_index("ix_order_items_merchant_order", "order_items", ["merchant_order_id"])
    op.create_index("ix_after_sale_requests_child_created", "after_sale_requests", ["merchant_order_id", "created_at"])
    op.create_index("ix_consumer_session_revocations_expires", "consumer_session_revocations", ["expires_at"])
    op.create_index("ix_consumer_sessions_expires", "consumer_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_consumer_sessions_expires", table_name="consumer_sessions")
    op.drop_index("ix_consumer_session_revocations_expires", table_name="consumer_session_revocations")
    op.drop_index("ix_after_sale_requests_child_created", table_name="after_sale_requests")
    op.drop_index("ix_order_items_merchant_order", table_name="order_items")
    op.drop_index("ix_merchant_orders_consumer_created", table_name="merchant_orders")
