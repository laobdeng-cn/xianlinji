"""Store playback milestones independently of consumer resume progress."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0049"
down_revision = "20261201_0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_replay_viewings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("replay_id", sa.Uuid(), sa.ForeignKey("live_replays.session_id", ondelete="CASCADE"), nullable=False),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("viewer_key", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("played_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ended", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("duration_ms BETWEEN 1000 AND 43200000 AND played_ms BETWEEN 0 AND duration_ms",
                           name="ck_replay_viewing_duration"),
    )
    op.create_index("ix_replay_viewing_replay_start", "live_replay_viewings", ["replay_id", "started_at"])


def downgrade() -> None:
    op.drop_table("live_replay_viewings")
