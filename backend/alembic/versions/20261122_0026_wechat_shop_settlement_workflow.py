"""Queue WeChat Shop settlement reconciliations and audit difference reviews."""

import sqlalchemy as sa
from alembic import op

revision = "20261122_0026"
down_revision = "20261122_0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wechat_shop_settlements", sa.Column("settlement_day", sa.Date()))
    op.create_index("ix_wechat_shop_settlements_settlement_day", "wechat_shop_settlements", ["settlement_day"])
    op.execute("""
        UPDATE wechat_shop_settlements
        SET settlement_day = ((evidence->>'settled_at')::timestamptz AT TIME ZONE 'Asia/Shanghai')::date
        WHERE evidence->>'order_state' IN ('60', '100') AND evidence->>'settled_at' IS NOT NULL
    """)
    op.create_index("ix_wechat_shop_order_store_paid", "wechat_shop_orders", ["store_id", "shop_appid", "paid_at"],
                    postgresql_where=sa.text("cash_paid"))
    op.create_table(
        "wechat_shop_settlement_jobs",
        sa.Column("order_snapshot_id", sa.Uuid(), sa.ForeignKey("wechat_shop_orders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("request_version", sa.Uuid(), nullable=False),
        sa.Column("lease", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.String(40)),
    )
    op.create_index("ix_wechat_shop_settlement_jobs_due", "wechat_shop_settlement_jobs", ["due_at", "order_snapshot_id"],
                    postgresql_where=sa.text("due_at IS NOT NULL"))
    op.execute("""
        INSERT INTO wechat_shop_settlement_jobs (order_snapshot_id, due_at, request_version)
        SELECT orders.id,
               GREATEST(now(),
                        ((COALESCE(orders.paid_at, orders.wechat_created_at) AT TIME ZONE 'Asia/Shanghai')::date
                        + interval '1 day 16 hours') AT TIME ZONE 'Asia/Shanghai'),
               gen_random_uuid()
        FROM wechat_shop_orders AS orders
        LEFT JOIN wechat_shop_settlements AS report ON report.order_snapshot_id = orders.id
        WHERE orders.cash_paid
          AND (report.status IS NULL OR report.status NOT IN ('matched', 'no_settlement')
               OR orders.wechat_updated_at > report.checked_at
               OR EXISTS (SELECT 1 FROM wechat_shop_refunds AS refunds
                          WHERE refunds.store_id = orders.store_id AND refunds.shop_appid = orders.shop_appid
                            AND refunds.order_id = orders.order_id AND refunds.updated_at > report.checked_at)
               OR COALESCE(orders.paid_at, orders.wechat_created_at) >= now() - interval '30 days')
    """)
    op.create_table(
        "wechat_shop_settlement_reviews",
        sa.Column("order_snapshot_id", sa.Uuid(),
                  sa.ForeignKey("wechat_shop_settlements.order_snapshot_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_wechat_shop_settlement_reviews_status", "wechat_shop_settlement_reviews", ["status"])
    op.create_table(
        "wechat_shop_settlement_review_events",
        sa.Column("order_snapshot_id", sa.Uuid(),
                  sa.ForeignKey("wechat_shop_settlement_reviews.order_snapshot_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("wechat_shop_settlement_review_events")
    op.drop_table("wechat_shop_settlement_reviews")
    op.drop_table("wechat_shop_settlement_jobs")
    op.drop_index("ix_wechat_shop_order_store_paid", table_name="wechat_shop_orders")
    op.drop_index("ix_wechat_shop_settlements_settlement_day", table_name="wechat_shop_settlements")
    op.drop_column("wechat_shop_settlements", "settlement_day")
