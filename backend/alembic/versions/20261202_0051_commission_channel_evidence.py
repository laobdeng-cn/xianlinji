"""Bind payout attempts to a channel and preserve verified result evidence."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0051"
down_revision = "20261201_0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, size in (("channel", 16), ("channel_account", 64), ("recipient_ref", 128), ("channel_reference", 80)):
        op.add_column("commission_payout_attempts", sa.Column(name, sa.String(size)))
    op.create_check_constraint(
        "ck_payout_attempt_channel_binding", "commission_payout_attempts",
        "(channel IS NULL AND channel_account IS NULL AND recipient_ref IS NULL AND channel_reference IS NULL) OR "
        "(channel IS NOT NULL AND channel_account IS NOT NULL AND recipient_ref IS NOT NULL)",
    )
    op.create_unique_constraint("uq_payout_channel_reference", "commission_payout_attempts",
                                ["channel", "channel_account", "channel_reference"])
    op.alter_column("withdrawal_events", "actor_user_id", nullable=True)
    op.create_table(
        "commission_payout_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("attempt_id", sa.Uuid(), sa.ForeignKey("commission_payout_attempts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("result", sa.String(16), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("channel_reference", sa.String(80)),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("attempt_id", "source", "event_id", name="uq_payout_evidence_event"),
    )
    op.create_index("ix_payout_evidence_attempt_time", "commission_payout_evidence", ["attempt_id", "created_at"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM commission_payout_attempts WHERE channel IS NOT NULL)")):
        raise RuntimeError("Channel payout bindings and evidence must be preserved before rollback.")
    op.drop_table("commission_payout_evidence")
    op.alter_column("withdrawal_events", "actor_user_id", nullable=False)
    op.drop_constraint("ck_payout_attempt_channel_binding", "commission_payout_attempts", type_="check")
    op.drop_constraint("uq_payout_channel_reference", "commission_payout_attempts", type_="unique")
    for name in ("channel_reference", "recipient_ref", "channel_account", "channel"):
        op.drop_column("commission_payout_attempts", name)
