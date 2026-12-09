"""Track verified WeChat Shop connections and product mapping checks."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_0021"
down_revision = "20261121_0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_shop_connections",
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("appid", sa.String(18), nullable=False),
        sa.Column("shop_name", sa.String(160)),
        sa.Column("credential_version", sa.String(64), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
    )
    op.add_column("wechat_shop_product_bindings", sa.Column(
        "verification_status", sa.String(24), server_default="unchecked", nullable=False,
    ))
    op.add_column("wechat_shop_product_bindings", sa.Column("checked_at", sa.DateTime(timezone=True)))
    op.add_column("wechat_shop_product_bindings", sa.Column("verification_generation", sa.Uuid()))


def downgrade() -> None:
    op.drop_column("wechat_shop_product_bindings", "verification_generation")
    op.drop_column("wechat_shop_product_bindings", "checked_at")
    op.drop_column("wechat_shop_product_bindings", "verification_status")
    op.drop_table("wechat_shop_connections")
