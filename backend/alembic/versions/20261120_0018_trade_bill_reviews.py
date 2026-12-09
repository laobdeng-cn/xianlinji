"""Retain verified WeChat transaction times and daily reconciliation decisions."""

from alembic import op
import sqlalchemy as sa

revision = "20261120_0018"
down_revision = "20261120_0017"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("consumer_orders", sa.Column("wx_pay_mchid", sa.String(32)))
    op.add_column("consumer_orders", sa.Column("wx_pay_appid", sa.String(64)))
    op.add_column("consumer_orders", sa.Column("wx_paid_at", sa.DateTime(timezone=True)))
    op.create_index("ix_consumer_orders_wechat_paid", "consumer_orders", ["wx_pay_mchid", "wx_pay_appid", "wx_paid_at"])
    op.add_column("refund_records", sa.Column("wx_accepted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_refund_records_wechat_accepted", "refund_records", ["wx_accepted_at"])
    op.create_table(
        "wechat_trade_bill_review_events",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_no", sa.String(10), nullable=False),
        sa.Column("appid", sa.String(64), nullable=False),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("record_key", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Uuid(), sa.ForeignKey("wechat_trade_bills.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("merchant_no", "appid", "bill_date", "record_key", "revision",
                            name="uq_trade_bill_review_revision"),
        sa.CheckConstraint("revision > 0", name="ck_trade_bill_review_revision"),
        sa.CheckConstraint("action IN ('start','close','accept','reopen')", name="ck_trade_bill_review_action"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM wechat_trade_bill_review_events)")):
        raise RuntimeError("Reconciliation audit events must be preserved. Apply a forward migration.")
    op.drop_table("wechat_trade_bill_review_events")
    op.drop_index("ix_refund_records_wechat_accepted", table_name="refund_records")
    op.drop_column("refund_records", "wx_accepted_at")
    op.drop_index("ix_consumer_orders_wechat_paid", table_name="consumer_orders")
    op.drop_column("consumer_orders", "wx_paid_at")
    op.drop_column("consumer_orders", "wx_pay_appid")
    op.drop_column("consumer_orders", "wx_pay_mchid")
