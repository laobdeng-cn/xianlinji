"""Add stored-value wallet settlement and local pickup fulfillment fields to consumer_orders."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0071"
down_revision = "20261219_0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("consumer_orders", sa.Column("wallet_applied_cents", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("consumer_orders", sa.Column("wallet_principal_cents", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("consumer_orders", sa.Column("wallet_bonus_cents", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("consumer_orders", sa.Column("wallet_refunded_cents", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("consumer_orders", sa.Column("fulfillment_mode", sa.String(length=20), nullable=False, server_default="delivery"))
    op.add_column(
        "consumer_orders",
        sa.Column(
            "pickup_point_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pickup_points.id", ondelete="SET NULL", name="fk_consumer_orders_pickup_point"),
            nullable=True,
        ),
    )
    op.add_column("consumer_orders", sa.Column("pickup_point_name_snapshot", sa.String(length=100), nullable=True))
    op.add_column("consumer_orders", sa.Column("pickup_point_address_snapshot", sa.String(length=255), nullable=True))
    op.add_column("consumer_orders", sa.Column("pickup_hours_snapshot", sa.String(length=120), nullable=True))
    op.add_column("consumer_orders", sa.Column("pickup_code", sa.String(length=24), nullable=True))
    op.add_column("consumer_orders", sa.Column("pickup_verified_at", sa.DateTime(timezone=True), nullable=True))

    op.create_check_constraint(
        "ck_consumer_orders_wallet_applied",
        "consumer_orders",
        "wallet_applied_cents >= 0 AND wallet_principal_cents >= 0 AND wallet_bonus_cents >= 0 "
        "AND wallet_refunded_cents >= 0 AND wallet_principal_cents + wallet_bonus_cents = wallet_applied_cents "
        "AND wallet_refunded_cents <= wallet_applied_cents",
    )
    op.create_check_constraint(
        "ck_consumer_orders_fulfillment_mode",
        "consumer_orders",
        "fulfillment_mode IN ('delivery','pickup')",
    )
    op.create_index(
        "uq_consumer_orders_pickup_code",
        "consumer_orders",
        ["pickup_code"],
        unique=True,
        postgresql_where=sa.text("pickup_code IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_consumer_orders_pickup_code", table_name="consumer_orders")
    op.drop_constraint("ck_consumer_orders_fulfillment_mode", "consumer_orders", type_="check")
    op.drop_constraint("ck_consumer_orders_wallet_applied", "consumer_orders", type_="check")
    op.drop_column("consumer_orders", "pickup_verified_at")
    op.drop_column("consumer_orders", "pickup_code")
    op.drop_column("consumer_orders", "pickup_hours_snapshot")
    op.drop_column("consumer_orders", "pickup_point_address_snapshot")
    op.drop_column("consumer_orders", "pickup_point_name_snapshot")
    op.drop_column("consumer_orders", "pickup_point_id")
    op.drop_column("consumer_orders", "fulfillment_mode")
    op.drop_column("consumer_orders", "wallet_refunded_cents")
    op.drop_column("consumer_orders", "wallet_bonus_cents")
    op.drop_column("consumer_orders", "wallet_principal_cents")
    op.drop_column("consumer_orders", "wallet_applied_cents")
