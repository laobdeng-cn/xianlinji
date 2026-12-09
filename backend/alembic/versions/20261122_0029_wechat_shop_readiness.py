"""Keep manual WeChat Shop pilot acceptance records."""

import sqlalchemy as sa
from alembic import op

revision = "20261122_0029"
down_revision = "20261122_0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_shop_acceptance_results",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("scope_key", sa.String(100), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('manual','passed','blocked')", name="ck_wechat_shop_acceptance_status"),
    )
    op.create_index("ix_wechat_shop_acceptance_scope", "wechat_shop_acceptance_results", ["store_id", "kind", "scope_key", "recorded_at"])


def downgrade() -> None:
    op.drop_table("wechat_shop_acceptance_results")
