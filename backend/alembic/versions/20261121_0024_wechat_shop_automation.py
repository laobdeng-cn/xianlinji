"""Persist WeChat Shop automatic sync timing and retry state."""

import sqlalchemy as sa
from alembic import op

revision = "20261121_0024"
down_revision = "20261121_0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for field in ("last_success_at", "last_automatic_at", "next_automatic_at", "authorization_blocked_at"):
        op.add_column("wechat_shop_sync", sa.Column(field, sa.DateTime(timezone=True)))
    op.add_column("wechat_shop_sync", sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    for field in ("consecutive_failures", "authorization_blocked_at", "next_automatic_at", "last_automatic_at", "last_success_at"):
        op.drop_column("wechat_shop_sync", field)
