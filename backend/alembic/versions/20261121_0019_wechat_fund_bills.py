"""Store BASIC fund statements and immutable reconciliation decisions."""

from alembic import op
import sqlalchemy as sa

revision = "20261121_0019"
down_revision = "20261120_0018"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wechat_fund_bills",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("merchant_no", sa.String(10), nullable=False),
        sa.Column("appid", sa.String(64), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("imported_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("totals", sa.JSON(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.UniqueConstraint("merchant_no", "appid", "file_sha256", name="uq_wechat_fund_bill_file"),
    )
    op.create_index("ix_wechat_fund_bill_scope_day", "wechat_fund_bills", ["merchant_no", "appid", "bill_date", "created_at"])
    op.create_table(
        "wechat_fund_bill_review_events",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_no", sa.String(10), nullable=False),
        sa.Column("appid", sa.String(64), nullable=False),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("record_key", sa.String(140), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Uuid(), sa.ForeignKey("wechat_fund_bills.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("merchant_no", "appid", "bill_date", "record_key", "revision", name="uq_fund_bill_review_revision"),
        sa.CheckConstraint("revision > 0", name="ck_fund_bill_review_revision"),
        sa.CheckConstraint("action IN ('start','close','accept','reopen')", name="ck_fund_bill_review_action"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM wechat_fund_bills)")):
        raise RuntimeError("Imported fund statements and their audit must be preserved. Apply a forward migration.")
    op.drop_table("wechat_fund_bill_review_events")
    op.drop_table("wechat_fund_bills")
