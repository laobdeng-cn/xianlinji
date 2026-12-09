"""Persist consumer favorites, follows and browsing history."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0033"
down_revision = "20261201_0032"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_library_entries",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("target_id", sa.Uuid(), primary_key=True),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('favorite','store_follow','live_follow','history')", name="ck_consumer_library_kind"),
    )
    op.create_index("ix_consumer_library_recent", "consumer_library_entries", ["user_id", "kind", "saved_at", "target_id"])


def downgrade():
    op.drop_table("consumer_library_entries")
