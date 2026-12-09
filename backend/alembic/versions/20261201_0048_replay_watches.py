"""Persist consumer playback progress and distinguish replacement recordings."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0048"
down_revision = "20261201_0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("live_replays", sa.Column("recording_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False))
    op.create_table(
        "consumer_replay_watches",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("replay_id", sa.Uuid(), sa.ForeignKey("live_replays.session_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("finished", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("store_name", sa.String(150), nullable=False),
        sa.Column("topic", sa.String(16), nullable=False),
        sa.Column("watched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("seconds BETWEEN 0 AND 43200 AND revision > 0", name="ck_replay_watch_progress"),
    )
    op.create_index("ix_replay_watch_user_time", "consumer_replay_watches", ["user_id", "watched_at", "replay_id"])


def downgrade() -> None:
    op.drop_table("consumer_replay_watches")
    op.drop_column("live_replays", "recording_id")
