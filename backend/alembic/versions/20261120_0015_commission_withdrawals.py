"""Persist withdrawal reservations, external references and audit events."""

import sqlalchemy as sa
from alembic import op

revision = "20261120_0015"
down_revision = "20261120_0014"
branch_labels = None
depends_on = None


def timestamps():
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def upgrade() -> None:
    op.create_table(
        "commission_withdrawals",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("promoter_id", sa.Uuid(), sa.ForeignKey("affiliate_profiles.user_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_request_id", sa.Uuid(), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="requested"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payout_reference", sa.String(80)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        *timestamps(),
        sa.UniqueConstraint("promoter_id", "client_request_id", name="uq_withdrawal_promoter_request"),
        sa.UniqueConstraint("payout_reference", name="uq_withdrawal_payout_reference"),
        sa.CheckConstraint("amount_cents > 0", name="ck_withdrawal_positive_amount"),
        sa.CheckConstraint("status IN ('requested','approved','processing','paid','rejected','cancelled')",
                           name="ck_withdrawal_status"),
        sa.CheckConstraint("(status = 'paid' AND payout_reference IS NOT NULL AND paid_at IS NOT NULL) OR (status <> 'paid' AND payout_reference IS NULL AND paid_at IS NULL)",
                           name="ck_withdrawal_paid_evidence"),
    )
    op.create_index("ix_withdrawals_status_created", "commission_withdrawals", ["status", "created_at"])
    op.create_table(
        "withdrawal_events",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("withdrawal_id", sa.Uuid(), sa.ForeignKey("commission_withdrawals.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("note", sa.String(500)),
        *timestamps(),
        sa.UniqueConstraint("withdrawal_id", "revision", name="uq_withdrawal_event_revision"),
    )


def downgrade() -> None:
    op.drop_table("withdrawal_events")
    op.drop_table("commission_withdrawals")
