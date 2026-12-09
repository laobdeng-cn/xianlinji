"""Add WeChat Channels destinations and reusable WeChat Shop product mappings."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_0020"
down_revision = "20261121_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("live_sessions", sa.Column("wechat_finder_id", sa.String(64)))
    op.add_column("live_sessions", sa.Column("wechat_feed_id", sa.String(256)))
    op.add_column("live_sessions", sa.Column("wechat_nonce_id", sa.String(256)))
    op.create_check_constraint(
        "ck_live_session_wechat_context", "live_sessions",
        "(wechat_feed_id IS NULL AND wechat_nonce_id IS NULL) OR "
        "(wechat_finder_id IS NOT NULL AND wechat_feed_id IS NOT NULL AND wechat_nonce_id IS NOT NULL)",
    )
    op.create_table(
        "wechat_shop_product_bindings",
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("shop_appid", sa.String(18), nullable=False),
        sa.Column("shop_product_id", sa.String(64), nullable=False),
        sa.Column("shop_sku_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_wechat_shop_binding_external_product", "wechat_shop_product_bindings", ["shop_appid", "shop_product_id"])


def downgrade() -> None:
    op.drop_table("wechat_shop_product_bindings")
    op.drop_constraint("ck_live_session_wechat_context", "live_sessions", type_="check")
    op.drop_column("live_sessions", "wechat_nonce_id")
    op.drop_column("live_sessions", "wechat_feed_id")
    op.drop_column("live_sessions", "wechat_finder_id")
