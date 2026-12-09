"""Add dual-mode live streaming metadata, comments, and room mutes."""

import sqlalchemy as sa
from alembic import op

revision = "20261208_0060"
down_revision = "20261207_0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("live_sessions", sa.Column("stream_mode", sa.String(length=24), nullable=False, server_default="self_hosted"))
    op.add_column("live_sessions", sa.Column("stream_key", sa.String(length=64), nullable=True))
    op.add_column("live_sessions", sa.Column("playback_hls_url", sa.String(length=512), nullable=True))
    op.add_column("live_sessions", sa.Column("playback_flv_url", sa.String(length=512), nullable=True))
    op.add_column("live_sessions", sa.Column("stream_online", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("live_sessions", sa.Column("active_coupon_id", sa.UUID(), nullable=True))
    op.add_column("live_sessions", sa.Column("like_count", sa.Integer(), nullable=False, server_default="0"))

    op.execute(
        "UPDATE live_sessions SET stream_mode = 'wechat_channels' WHERE wechat_finder_id IS NOT NULL"
    )
    op.execute(
        "UPDATE live_sessions SET stream_key = replace(id::text, '-', '') WHERE stream_key IS NULL"
    )

    op.create_check_constraint(
        "ck_live_session_stream_mode",
        "live_sessions",
        "stream_mode IN ('self_hosted','cloud_cdn','wechat_channels')",
    )
    op.create_check_constraint("ck_live_session_like_count", "live_sessions", "like_count >= 0")
    op.create_foreign_key(
        "fk_live_sessions_active_coupon",
        "live_sessions",
        "coupon_campaigns",
        ["active_coupon_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("uq_live_sessions_stream_key", "live_sessions", ["stream_key"], unique=True)

    op.create_table(
        "live_comments",
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("sender_role", sa.String(length=16), nullable=False, server_default="consumer"),
        sa.Column("sender_name", sa.String(length=64), nullable=False),
        sa.Column("content", sa.String(length=300), nullable=False),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("sender_role IN ('consumer','merchant','system')", name="ck_live_comment_role"),
        sa.ForeignKeyConstraint(["session_id"], ["live_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_live_comments_session_created", "live_comments", ["session_id", "created_at"])

    op.create_table(
        "live_room_mutes",
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("muted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["live_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("session_id", "user_id"),
    )


def downgrade() -> None:
    op.drop_table("live_room_mutes")
    op.drop_index("ix_live_comments_session_created", table_name="live_comments")
    op.drop_table("live_comments")
    op.drop_index("uq_live_sessions_stream_key", table_name="live_sessions")
    op.drop_constraint("fk_live_sessions_active_coupon", "live_sessions", type_="foreignkey")
    op.drop_constraint("ck_live_session_like_count", "live_sessions", type_="check")
    op.drop_constraint("ck_live_session_stream_mode", "live_sessions", type_="check")
    op.drop_column("live_sessions", "like_count")
    op.drop_column("live_sessions", "active_coupon_id")
    op.drop_column("live_sessions", "stream_online")
    op.drop_column("live_sessions", "playback_flv_url")
    op.drop_column("live_sessions", "playback_hls_url")
    op.drop_column("live_sessions", "stream_key")
    op.drop_column("live_sessions", "stream_mode")
