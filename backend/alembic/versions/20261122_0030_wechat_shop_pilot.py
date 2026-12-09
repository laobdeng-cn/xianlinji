"""Keep the scope and audit history of the first public WeChat Shop pilot."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261122_0030"
down_revision = "20261122_0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_shop_pilot_events",
        sa.Column("revision", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="SET NULL")),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("live_sessions.id", ondelete="SET NULL")),
        sa.Column("store_name", sa.String(160), nullable=False),
        sa.Column("session_title", sa.String(100), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("exposure", JSONB(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("state IN ('preview','open','paused')", name="ck_wechat_shop_pilot_state"),
    )
    op.create_index("ix_wechat_shop_pilot_session", "wechat_shop_pilot_events", ["session_id"])


def downgrade() -> None:
    op.drop_table("wechat_shop_pilot_events")
