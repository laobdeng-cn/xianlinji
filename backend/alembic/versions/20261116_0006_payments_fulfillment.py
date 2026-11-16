"""Phase 6B: payment lifecycle / notification audit / shipment metadata.

Revision ID: 20261116_0006
Revises: 20261116_0005
"""
from collections.abc import Sequence
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261116_0006"
down_revision: str | None = "20261116_0005"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

def upgrade() -> None:
    op.add_column("consumer_orders", sa.Column("payment_initiated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("consumer_orders", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("consumer_orders", sa.Column("wx_transaction_id", sa.String(64), nullable=True))
    op.add_column("consumer_orders", sa.Column("payment_exception", sa.String(120), nullable=True))
    op.create_unique_constraint("uq_consumer_orders_wx_transaction_id", "consumer_orders", ["wx_transaction_id"])
    op.add_column("merchant_orders", sa.Column("shipping_carrier", sa.String(80), nullable=True))
    op.add_column("merchant_orders", sa.Column("shipping_tracking", sa.String(100), nullable=True))
    op.add_column("merchant_orders", sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("merchant_orders", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "payment_notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("consumer_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("reason", sa.String(120), nullable=True),
        sa.Column("transaction_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("event_id", name="uq_payment_notification_event_id"),
    )

def downgrade() -> None:
    op.drop_table("payment_notifications")
    for name in ("completed_at", "shipped_at", "shipping_tracking", "shipping_carrier"):
        op.drop_column("merchant_orders", name)
    op.drop_constraint("uq_consumer_orders_wx_transaction_id", "consumer_orders", type_="unique")
    for name in ("payment_exception", "wx_transaction_id", "paid_at", "payment_initiated_at"):
        op.drop_column("consumer_orders", name)
