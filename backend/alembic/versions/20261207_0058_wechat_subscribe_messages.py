"""Add WeChat subscribe message authorizations and delivery queue."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_0058"
down_revision = "20261207_0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_subscribe_authorizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scene", sa.String(32), nullable=False),
        sa.Column("template_id", sa.String(128), nullable=False),
        sa.Column("remaining_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "scene", "template_id", name="uq_wx_subscribe_user_scene_tpl"),
        sa.CheckConstraint("scene IN ('order_shipped','refund_updated','live_started')", name="ck_wx_subscribe_scene"),
        sa.CheckConstraint("remaining_count >= 0", name="ck_wx_subscribe_remaining"),
    )
    op.create_index("ix_wx_subscribe_auth_user_scene", "wechat_subscribe_authorizations", ["user_id", "scene"])

    op.create_table(
        "wechat_subscribe_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("event_key", sa.String(160), unique=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scene", sa.String(32), nullable=False),
        sa.Column("template_id", sa.String(128), nullable=False),
        sa.Column("page", sa.String(300), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("scene IN ('order_shipped','refund_updated','live_started')", name="ck_wx_subscribe_delivery_scene"),
        sa.CheckConstraint("status IN ('queued','sent','failed','skipped_unconfigured')", name="ck_wx_subscribe_delivery_status"),
    )
    op.create_index("ix_wx_subscribe_deliveries_status_created", "wechat_subscribe_deliveries", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_wx_subscribe_deliveries_status_created", table_name="wechat_subscribe_deliveries")
    op.drop_table("wechat_subscribe_deliveries")
    op.drop_index("ix_wx_subscribe_auth_user_scene", table_name="wechat_subscribe_authorizations")
    op.drop_table("wechat_subscribe_authorizations")
