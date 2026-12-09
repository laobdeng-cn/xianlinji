"""Add opt-in local delivery configuration and booking snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261119_0011"
down_revision = "20261117_0010"
branch_labels = None
depends_on = None


def timestamps():
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def upgrade() -> None:
    op.create_table(
        "delivery_rules",
        sa.Column("store_id", UUID(as_uuid=True), sa.ForeignKey("stores.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("province", sa.String(80), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("districts", sa.JSON(), nullable=False),
        sa.Column("fee", sa.Numeric(10, 2), nullable=False),
        *timestamps(),
        sa.CheckConstraint("fee >= 0", name="ck_delivery_rule_fee"),
    )
    op.create_table(
        "delivery_slots",
        sa.Column("id", UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("store_id", UUID(as_uuid=True), sa.ForeignKey("delivery_rules.store_id"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        *timestamps(),
        sa.UniqueConstraint("store_id", "starts_at", name="uq_delivery_slot_store_start"),
        sa.CheckConstraint("ends_at > starts_at AND capacity > 0", name="ck_delivery_slot_window_capacity"),
    )
    op.add_column("merchant_orders", sa.Column("delivery_fee", sa.Numeric(10, 2), server_default="0", nullable=False))
    op.add_column("merchant_orders", sa.Column("delivery_slot_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_merchant_orders_delivery_slot", "merchant_orders", "delivery_slots", ["delivery_slot_id"], ["id"])
    op.create_check_constraint("ck_merchant_order_delivery_fee", "merchant_orders", "delivery_fee >= 0")
    op.create_index("ix_merchant_orders_delivery_slot", "merchant_orders", ["delivery_slot_id"])


def downgrade() -> None:
    op.drop_index("ix_merchant_orders_delivery_slot", table_name="merchant_orders")
    op.drop_constraint("ck_merchant_order_delivery_fee", "merchant_orders", type_="check")
    op.drop_constraint("fk_merchant_orders_delivery_slot", "merchant_orders", type_="foreignkey")
    op.drop_column("merchant_orders", "delivery_slot_id")
    op.drop_column("merchant_orders", "delivery_fee")
    op.drop_table("delivery_slots")
    op.drop_table("delivery_rules")
