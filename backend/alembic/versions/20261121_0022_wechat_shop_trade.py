"""Persist WeChat Shop trade snapshots and resumable sync checkpoints."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261121_0022"
down_revision = "20261121_0021"
branch_labels = None
depends_on = None


def trade_columns():
    return (
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("shop_appid", sa.String(18), nullable=False),
        sa.Column("order_id", sa.String(64), nullable=False),
        sa.Column("wechat_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wechat_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def upgrade() -> None:
    op.create_table(
        "wechat_shop_orders", *trade_columns(),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("order_amount_cents", sa.BigInteger()),
        sa.Column("freight_cents", sa.BigInteger()),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("items", JSONB(), nullable=False),
        sa.Column("unmatched_items", sa.Integer(), nullable=False),
        sa.UniqueConstraint("store_id", "shop_appid", "order_id", name="uq_wechat_shop_order_external"),
    )
    op.create_index("ix_wechat_shop_order_store_updated", "wechat_shop_orders", ["store_id", "wechat_updated_at", "id"])
    op.create_table(
        "wechat_shop_refunds", *trade_columns(),
        sa.Column("refund_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(80), nullable=False),
        sa.Column("refund_type", sa.String(40)),
        sa.Column("amount_cents", sa.BigInteger()),
        sa.Column("product_id", sa.String(64)),
        sa.Column("sku_id", sa.String(64)),
        sa.Column("quantity", sa.Integer()),
        sa.Column("local_product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="SET NULL")),
        sa.UniqueConstraint("store_id", "shop_appid", "refund_id", name="uq_wechat_shop_refund_external"),
    )
    op.create_index("ix_wechat_shop_refund_shop_order", "wechat_shop_refunds", ["store_id", "shop_appid", "order_id"])
    op.create_index("ix_wechat_shop_refund_store_updated", "wechat_shop_refunds", ["store_id", "wechat_updated_at", "id"])
    op.create_table(
        "wechat_shop_sync",
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("shop_appid", sa.String(18), primary_key=True),
        sa.Column("kind", sa.String(10), primary_key=True),
        sa.Column("checkpoint", sa.BigInteger()),
        sa.Column("run_start", sa.BigInteger()),
        sa.Column("run_end", sa.BigInteger()),
        sa.Column("window_start", sa.BigInteger()),
        sa.Column("window_end", sa.BigInteger()),
        sa.Column("manual", sa.Boolean(), nullable=False),
        sa.Column("cursor", sa.Text()),
        sa.Column("pending_ids", JSONB(), nullable=False),
        sa.Column("next_cursor", sa.Text()),
        sa.Column("lease", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("processed", sa.Integer(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.String(40)),
    )


def downgrade() -> None:
    op.drop_table("wechat_shop_sync")
    op.drop_table("wechat_shop_refunds")
    op.drop_table("wechat_shop_orders")
