"""Record isolated payout attempts without dropping pending reservations."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0050"
down_revision = "20261201_0049"
branch_labels = None
depends_on = None

OLD_STATUSES = "'requested','approved','processing','paid','rejected','cancelled'"


def upgrade() -> None:
    op.drop_constraint("ck_withdrawal_status", "commission_withdrawals", type_="check")
    op.create_check_constraint("ck_withdrawal_status", "commission_withdrawals",
                               f"status IN ({OLD_STATUSES},'payout_pending')")
    op.add_column("commission_withdrawals", sa.Column("payout_mode", sa.String(16)))
    op.create_check_constraint("ck_withdrawal_payout_mode", "commission_withdrawals",
                               "payout_mode IS NULL OR (payout_mode = 'sandbox' AND status = 'paid')")
    op.create_table(
        "commission_payout_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("withdrawal_id", sa.Uuid(), sa.ForeignKey("commission_withdrawals.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount_cents > 0", name="ck_payout_attempt_amount"),
        sa.CheckConstraint(
            "(status IN ('processing','unknown') AND resolved_at IS NULL) OR "
            "(status IN ('succeeded','failed') AND resolved_at IS NOT NULL)", name="ck_payout_attempt_resolution",
        ),
    )
    op.create_index("ix_payout_attempt_withdrawal_time", "commission_payout_attempts", ["withdrawal_id", "created_at"])
    op.create_index("uq_payout_attempt_open", "commission_payout_attempts", ["withdrawal_id"], unique=True,
                    postgresql_where=sa.text("status IN ('processing','unknown')"))
    op.create_index("uq_payout_attempt_success", "commission_payout_attempts", ["withdrawal_id"], unique=True,
                    postgresql_where=sa.text("status = 'succeeded'"))
    op.add_column("withdrawal_events", sa.Column("operation_id", sa.Uuid()))
    op.add_column("withdrawal_events", sa.Column("payout_attempt_id", sa.Uuid()))
    op.create_foreign_key("fk_withdrawal_event_payout_attempt", "withdrawal_events", "commission_payout_attempts",
                          ["payout_attempt_id"], ["id"], ondelete="RESTRICT")
    op.create_unique_constraint("uq_withdrawal_event_operation", "withdrawal_events", ["withdrawal_id", "operation_id"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM commission_payout_attempts)")):
        raise RuntimeError("Payout audit records must be preserved. Restore the previous database backup to roll back.")
    op.drop_constraint("uq_withdrawal_event_operation", "withdrawal_events", type_="unique")
    op.drop_constraint("fk_withdrawal_event_payout_attempt", "withdrawal_events", type_="foreignkey")
    op.drop_column("withdrawal_events", "payout_attempt_id")
    op.drop_column("withdrawal_events", "operation_id")
    op.drop_table("commission_payout_attempts")
    op.drop_constraint("ck_withdrawal_payout_mode", "commission_withdrawals", type_="check")
    op.drop_column("commission_withdrawals", "payout_mode")
    op.drop_constraint("ck_withdrawal_status", "commission_withdrawals", type_="check")
    op.create_check_constraint("ck_withdrawal_status", "commission_withdrawals", f"status IN ({OLD_STATUSES})")
