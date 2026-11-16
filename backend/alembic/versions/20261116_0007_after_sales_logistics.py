"""Phase 6B.2: order logistics, after-sales requests and payment investigation trails.

Revision ID: 20261116_0007
Revises: 20261116_0006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261116_0007"
down_revision = "20261116_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "logistics_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_logistics_events_order_created", "logistics_events", ["merchant_order_id", "created_at"])
    op.create_table(
        "after_sale_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("consumer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requested_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="requested"),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("merchant_order_id", name="uq_after_sale_merchant_order"),
        sa.CheckConstraint("status IN ('requested','approved_pending_refund','rejected')", name="ck_after_sale_status"),
        sa.CheckConstraint("requested_amount > 0", name="ck_after_sale_amount"),
    )
    op.create_index("ix_after_sales_consumer_created", "after_sale_requests", ["consumer_user_id", "created_at"])
    op.create_table(
        "after_sale_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_after_sale_events_request", "after_sale_events", ["request_id", "created_at"])
    op.create_table(
        "payment_investigations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("consumer_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("remote_state", sa.String(32), nullable=False),
        sa.Column("result", sa.String(40), nullable=False),
        sa.Column("note", sa.String(250), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_payment_investigations_order_created", "payment_investigations", ["consumer_order_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_payment_investigations_order_created", table_name="payment_investigations")
    op.drop_table("payment_investigations")
    op.drop_index("ix_after_sale_events_request", table_name="after_sale_events")
    op.drop_table("after_sale_events")
    op.drop_index("ix_after_sales_consumer_created", table_name="after_sale_requests")
    op.drop_table("after_sale_requests")
    op.drop_index("ix_logistics_events_order_created", table_name="logistics_events")
    op.drop_table("logistics_events")
