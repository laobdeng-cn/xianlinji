"""Store a replay category for the storefront feed."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0047"
down_revision = "20261201_0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("live_replays", sa.Column("topic", sa.String(16), server_default="农产直供", nullable=False))
    op.create_check_constraint("ck_live_replay_topic", "live_replays",
                               "topic IN ('农产直供','产地溯源','种养科普','活动专场')")


def downgrade() -> None:
    op.drop_constraint("ck_live_replay_topic", "live_replays", type_="check")
    op.drop_column("live_replays", "topic")
