"""Scope WeChat merchant transfer evidence to its merchant and AppID."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0052"
down_revision = "20261202_0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("commission_payout_attempts", sa.Column("channel_appid", sa.String(64)))
    op.add_column("commission_payout_evidence", sa.Column("channel_state", sa.String(32)))
    op.create_check_constraint(
        "ck_payout_attempt_wechat_binding", "commission_payout_attempts",
        "(channel IS NOT DISTINCT FROM 'wechat_transfer' AND mode = 'wechat_transfer' AND channel_appid IS NOT NULL) OR "
        "(channel IS DISTINCT FROM 'wechat_transfer' AND mode <> 'wechat_transfer' AND channel_appid IS NULL)",
    )
    op.drop_constraint("ck_withdrawal_payout_mode", "commission_withdrawals", type_="check")
    op.create_check_constraint(
        "ck_withdrawal_payout_mode", "commission_withdrawals",
        "payout_mode IS NULL OR (payout_mode IN ('sandbox','wechat_transfer') AND status = 'paid')",
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM commission_payout_attempts WHERE channel = 'wechat_transfer')")):
        raise RuntimeError("WeChat transfer bindings and evidence must be preserved before rollback.")
    op.drop_constraint("ck_withdrawal_payout_mode", "commission_withdrawals", type_="check")
    op.create_check_constraint(
        "ck_withdrawal_payout_mode", "commission_withdrawals",
        "payout_mode IS NULL OR (payout_mode = 'sandbox' AND status = 'paid')",
    )
    op.drop_constraint("ck_payout_attempt_wechat_binding", "commission_payout_attempts", type_="check")
    op.drop_column("commission_payout_evidence", "channel_state")
    op.drop_column("commission_payout_attempts", "channel_appid")
