"""Persist a per-payment shipment report and official courier codes."""

import sqlalchemy as sa
from alembic import op

revision = "20261119_0012"
down_revision = "20261119_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("merchant_orders", sa.Column("shipping_provider_code", sa.String(128), nullable=True))
    op.create_table(
        "wechat_shipping_reports",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("rechecked_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("rechecked_at", sa.DateTime(timezone=True)),
        sa.Column("synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_code", sa.String(80)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('queued','processing','retry_wait','synced','needs_review')",
                           name="ck_wechat_shipping_report_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_wechat_shipping_report_attempts"),
    )
    op.create_index("ix_wechat_shipping_reports_due", "wechat_shipping_reports", ["status", "available_at"])


def downgrade() -> None:
    op.drop_table("wechat_shipping_reports")
    op.drop_column("merchant_orders", "shipping_provider_code")
