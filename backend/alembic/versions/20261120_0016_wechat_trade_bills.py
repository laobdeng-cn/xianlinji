"""Record normalized, offline WeChat Pay trade bill imports."""

import sqlalchemy as sa
from alembic import op

revision = "20261120_0016"
down_revision = "20261120_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wechat_trade_bills",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("merchant_no", sa.String(10), nullable=False),
        sa.Column("appid", sa.String(64), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("imported_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("ignored_count", sa.Integer(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.UniqueConstraint("merchant_no", "appid", "file_sha256", name="uq_wechat_trade_bill_file"),
    )
    op.create_index("ix_wechat_trade_bill_scope_day", "wechat_trade_bills", ["merchant_no", "appid", "bill_date", "created_at"])


def downgrade() -> None:
    op.drop_table("wechat_trade_bills")
