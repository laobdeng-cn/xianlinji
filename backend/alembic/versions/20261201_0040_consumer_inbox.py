"""Authoritative account inbox, shared announcements and read receipts."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0040"
down_revision = "20261201_0039"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_messages",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("event_key", sa.String(140), nullable=False, unique=True),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("title", sa.String(90), nullable=False),
        sa.Column("body", sa.String(800), nullable=False),
        sa.Column("target", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("category IN ('order','offers','live','system')", name="ck_consumer_message_category"),
    )
    op.create_index("ix_consumer_message_inbox", "consumer_messages", ["user_id", "created_at", "id"])
    op.create_table(
        "consumer_message_reads",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("consumer_messages.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "consumer_message_preferences",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        *(sa.Column(key, sa.Boolean(), nullable=False, server_default=sa.true()) for key in ("order", "offers", "live", "system")),
    )


def downgrade():
    op.drop_table("consumer_message_preferences")
    op.drop_table("consumer_message_reads")
    op.drop_table("consumer_messages")
