"""Persist published WeChat Shop account days and reverse reconciliation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "20261122_0027"
down_revision = "20261122_0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_shop_periods",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shop_appid", sa.String(18), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("published_generation", sa.Integer()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("next_page", sa.Integer(), nullable=False),
        sa.Column("cursor", sa.Text()),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("lease", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(40)),
        sa.UniqueConstraint("store_id", "shop_appid", "day", name="uq_wechat_shop_period_day"),
    )
    op.create_index("ix_wechat_shop_period_work", "wechat_shop_periods", ["store_id", "shop_appid", "due_at"])
    op.create_table(
        "wechat_shop_period_flows",
        sa.Column("period_id", sa.Uuid(), sa.ForeignKey("wechat_shop_periods.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("generation", sa.Integer(), primary_key=True),
        sa.Column("flow_id", sa.String(64), primary_key=True),
        sa.Column("kind", sa.Integer()),
        sa.Column("direction", sa.Integer()),
        sa.Column("cents", sa.BigInteger()),
        sa.Column("booked_at", sa.DateTime(timezone=True)),
        sa.Column("order_refs", ARRAY(sa.String(64)), nullable=False),
        sa.Column("refund_refs", ARRAY(sa.String(64)), nullable=False),
        sa.Column("issue", sa.String(32)),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("resolved_order", sa.String(64)),
        sa.Column("order_snapshot_id", sa.Uuid(), sa.ForeignKey("wechat_shop_orders.id", ondelete="SET NULL")),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dirty", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_wechat_shop_period_flows_dirty", "wechat_shop_period_flows", ["period_id", "generation"],
                    postgresql_where=sa.text("dirty"))
    for column in ("order_refs", "refund_refs"):
        op.create_index(f"ix_wechat_shop_period_flows_{column}", "wechat_shop_period_flows", [column], postgresql_using="gin")
    op.create_index("ix_wechat_shop_period_flows_order", "wechat_shop_period_flows", ["resolved_order"])
    op.create_table(
        "wechat_shop_period_cases",
        sa.Column("period_id", sa.Uuid(), sa.ForeignKey("wechat_shop_periods.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("flow_id", sa.String(64), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wechat_shop_period_events",
        sa.Column("period_id", sa.Uuid(), primary_key=True),
        sa.Column("flow_id", sa.String(64), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["period_id", "flow_id"],
                                ["wechat_shop_period_cases.period_id", "wechat_shop_period_cases.flow_id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    for table in ("wechat_shop_period_events", "wechat_shop_period_cases", "wechat_shop_period_flows", "wechat_shop_periods"):
        op.drop_table(table)
