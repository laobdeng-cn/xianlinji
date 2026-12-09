"""Capture explicit WeChat Shop live order evidence and a unique session mapping."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_0023"
down_revision = "20261121_0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wechat_shop_orders", sa.Column("source_scene", sa.Integer()))
    op.add_column("wechat_shop_orders", sa.Column("source_finder_id", sa.String(64)))
    op.add_column("wechat_shop_orders", sa.Column("source_live_id", sa.String(512)))
    op.add_column("wechat_shop_orders", sa.Column("cash_paid", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index(
        "ix_wechat_shop_order_live_source", "wechat_shop_orders",
        ["store_id", "shop_appid", "source_finder_id", "source_live_id"],
        postgresql_where=sa.text("source_scene = 2"),
    )
    op.create_table(
        "wechat_shop_live_bindings",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shop_appid", sa.String(18), nullable=False),
        sa.Column("finder_id", sa.String(64), nullable=False),
        sa.Column("live_id", sa.String(512), nullable=False),
        sa.Column("title", sa.String(160)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("evidence_order_id", sa.String(64)),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("store_id", "shop_appid", "finder_id", "live_id", name="uq_wechat_shop_live_source"),
    )


def downgrade() -> None:
    op.drop_table("wechat_shop_live_bindings")
    op.drop_index("ix_wechat_shop_order_live_source", table_name="wechat_shop_orders")
    for field in ("cash_paid", "source_live_id", "source_finder_id", "source_scene"):
        op.drop_column("wechat_shop_orders", field)
