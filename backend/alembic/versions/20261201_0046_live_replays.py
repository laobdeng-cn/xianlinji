"""Add merchant-managed live replays and their publication state."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0046"
down_revision = "20261201_0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_replays",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("live_sessions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("status", sa.String(12), server_default="draft", nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("video_key", sa.String(60)),
        sa.Column("cover_key", sa.String(60)),
        sa.Column("publication_id", sa.Uuid()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('draft','published','withdrawn')", name="ck_live_replay_status"),
        sa.CheckConstraint("duration_seconds BETWEEN 1 AND 43200", name="ck_live_replay_duration"),
        sa.CheckConstraint(
            "status <> 'published' OR (video_key IS NOT NULL AND cover_key IS NOT NULL "
            "AND publication_id IS NOT NULL AND published_at IS NOT NULL AND expires_at > published_at)",
            name="ck_live_replay_publication",
        ),
    )
    op.create_index("ix_live_replays_status_expiry", "live_replays", ["status", "expires_at"])


def downgrade() -> None:
    op.drop_table("live_replays")
