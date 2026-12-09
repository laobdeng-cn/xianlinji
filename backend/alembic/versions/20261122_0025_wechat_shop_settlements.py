"""Store read-only WeChat Shop reconciliation snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261122_0025"
down_revision = "20261121_0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_shop_settlements",
        sa.Column("order_snapshot_id", sa.Uuid(), sa.ForeignKey("wechat_shop_orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("evidence", JSONB(), nullable=False),
    )
    op.create_index("ix_wechat_shop_settlements_status", "wechat_shop_settlements", ["status"])


def downgrade() -> None:
    op.drop_table("wechat_shop_settlements")
