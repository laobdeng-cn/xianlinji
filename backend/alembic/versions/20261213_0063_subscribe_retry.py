"""Delay only retries that are known safe to send again."""

import sqlalchemy as sa
from alembic import op

revision = "20261213_0063"
down_revision = "20261212_0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wechat_subscribe_deliveries", sa.Column("retry_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("wechat_subscribe_deliveries", "retry_at")
