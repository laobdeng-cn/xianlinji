"""Add explicit per-channel refund breakdown columns to refund_records.

Revision ID: 20261220_0074
Revises: 20261219_0073
Create Date: 2026-12-20 15:10:00
"""

from alembic import op
import sqlalchemy as sa

revision = "20261220_0074"
down_revision = "20261219_0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "refund_records",
        sa.Column("wechat_refund_cents", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "refund_records",
        sa.Column("wallet_refund_cents", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "refund_records",
        sa.Column("wallet_principal_refund_cents", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "refund_records",
        sa.Column("wallet_bonus_refund_cents", sa.BigInteger(), nullable=False, server_default="0"),
    )

    # Backfill pure wallet refund records
    op.execute(
        """
        UPDATE refund_records
        SET wechat_refund_cents = 0,
            wallet_refund_cents = refund_cents
        WHERE original_transaction_id LIKE 'WALLET-%'
        """
    )

    # Backfill WeChat and mixed WeChat+Wallet refund records
    op.execute(
        """
        UPDATE refund_records AS r
        SET wechat_refund_cents = r.refund_cents,
            wallet_refund_cents = CASE
                WHEN co.wallet_applied_cents > 0
                     AND CAST(ROUND(asr.requested_amount * 100) AS BIGINT) > r.refund_cents
                THEN LEAST(
                    GREATEST(co.wallet_refunded_cents, 0),
                    CAST(ROUND(asr.requested_amount * 100) AS BIGINT) - r.refund_cents
                )
                ELSE 0
            END
        FROM after_sale_requests AS asr, consumer_orders AS co
        WHERE r.after_sale_request_id = asr.id
          AND r.consumer_order_id = co.id
          AND r.original_transaction_id NOT LIKE 'WALLET-%'
        """
    )


def downgrade() -> None:
    op.drop_column("refund_records", "wallet_bonus_refund_cents")
    op.drop_column("refund_records", "wallet_principal_refund_cents")
    op.drop_column("refund_records", "wallet_refund_cents")
    op.drop_column("refund_records", "wechat_refund_cents")
