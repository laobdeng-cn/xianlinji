"""Track WeChat Shop operational incidents and proof of recovery."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261122_0028"
down_revision = "20261122_0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wechat_shop_sync", sa.Column("last_failure_at", sa.DateTime(timezone=True)))
    op.add_column("wechat_shop_sync", sa.Column("last_incremental_success_at", sa.DateTime(timezone=True)))
    op.add_column("wechat_shop_periods", sa.Column("last_failure_at", sa.DateTime(timezone=True)))
    op.create_table(
        "wechat_shop_alerts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shop_appid", sa.String(18), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("subject", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.CheckConstraint("(status IN ('open','handling') AND ended_at IS NULL) OR "
                           "(status IN ('recovered','inactive') AND ended_at IS NOT NULL)",
                           name="ck_wechat_shop_alert_lifecycle"),
    )
    op.create_index("uq_wechat_shop_alert_active_scope", "wechat_shop_alerts", ["store_id", "shop_appid", "kind", "subject"],
                    unique=True, postgresql_where=sa.text("ended_at IS NULL"))
    op.create_index("ix_wechat_shop_alert_store_time", "wechat_shop_alerts", ["store_id", "opened_at"])
    op.create_table(
        "wechat_shop_alert_events",
        sa.Column("alert_id", sa.Uuid(), sa.ForeignKey("wechat_shop_alerts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("wechat_shop_alert_events")
    op.drop_table("wechat_shop_alerts")
    op.drop_column("wechat_shop_periods", "last_failure_at")
    op.drop_column("wechat_shop_sync", "last_incremental_success_at")
    op.drop_column("wechat_shop_sync", "last_failure_at")
