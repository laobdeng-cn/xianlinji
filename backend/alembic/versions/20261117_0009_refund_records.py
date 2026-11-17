"""Phase 6C: distinct refund states and auditable signed provider results.

Revision ID: 20261117_0009
Revises: 20261117_0008
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261117_0009"
down_revision = "20261117_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refund_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("after_sale_request_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("consumer_order_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("out_refund_no", sa.String(64), nullable=False),
        sa.Column("original_transaction_id", sa.String(64), nullable=False),
        sa.Column("refund_cents", sa.BigInteger(), nullable=False),
        sa.Column("total_cents", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="submitting"),
        sa.Column("wx_refund_id", sa.String(64), nullable=True),
        sa.Column("exception_code", sa.String(120), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("after_sale_request_id", name="uq_refund_after_sale"),
        sa.UniqueConstraint("out_refund_no", name="uq_refund_out_refund_no"),
        sa.CheckConstraint("refund_cents > 0 AND total_cents >= refund_cents", name="ck_refund_amount"),
        sa.CheckConstraint(
            "state IN ('submitting','processing','succeeded','closed','abnormal','verification_required')",
            name="ck_refund_state",
        ),
    )
    op.create_index("ix_refund_records_state_created", "refund_records", ["state", "created_at"])
    op.create_table(
        "refund_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("refund_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("refund_records.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("source", sa.String(24), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("note", sa.String(250), nullable=True),
        sa.Column("provider_event_id", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("provider_event_id", name="uq_refund_event_provider_id"),
    )
    op.create_index("ix_refund_events_refund_created", "refund_events", ["refund_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_refund_events_refund_created", table_name="refund_events")
    op.drop_table("refund_events")
    op.drop_index("ix_refund_records_state_created", table_name="refund_records")
    op.drop_table("refund_records")
