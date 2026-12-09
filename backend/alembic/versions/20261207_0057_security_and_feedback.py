"""Add consumer sessions, security audit events, and consumer feedback tickets."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_0057"
down_revision = "20261207_0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "consumer_sessions",
        sa.Column("token_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("device_label", sa.String(120), nullable=False, server_default="微信小程序"),
        sa.Column("ip_hint", sa.String(64), nullable=True),
        sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("provider IN ('wechat','phone','dev','preview')", name="ck_consumer_sessions_provider"),
    )
    op.create_index("ix_consumer_sessions_user_created", "consumer_sessions", ["user_id", "created_at"])

    op.create_table(
        "consumer_security_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("detail", sa.String(200), nullable=False),
        sa.Column("ip_hint", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_consumer_security_events_user_created", "consumer_security_events", ["user_id", "created_at"])

    op.create_table(
        "consumer_feedback_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("content", sa.String(1000), nullable=False),
        sa.Column("contact", sa.String(64), nullable=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("consumer_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("platform_reply", sa.String(1000), nullable=True),
        sa.Column("replied_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "category IN ('order','delivery','after_sale','invoice','account','suggestion','other')",
            name="ck_consumer_feedback_category",
        ),
        sa.CheckConstraint("status IN ('open','replied','closed')", name="ck_consumer_feedback_status"),
    )
    op.create_index("ix_consumer_feedback_user_created", "consumer_feedback_tickets", ["user_id", "created_at"])
    op.create_index("ix_consumer_feedback_status_created", "consumer_feedback_tickets", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_consumer_feedback_status_created", table_name="consumer_feedback_tickets")
    op.drop_index("ix_consumer_feedback_user_created", table_name="consumer_feedback_tickets")
    op.drop_table("consumer_feedback_tickets")
    op.drop_index("ix_consumer_security_events_user_created", table_name="consumer_security_events")
    op.drop_table("consumer_security_events")
    op.drop_index("ix_consumer_sessions_user_created", table_name="consumer_sessions")
    op.drop_table("consumer_sessions")
