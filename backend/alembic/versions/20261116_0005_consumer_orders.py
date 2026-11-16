"""Phase 6: delivery addresses and multi-store order foundation.

Revision ID: 20261116_0005
Revises: 20261114_0004
"""

from collections.abc import Sequence
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261116_0005"
down_revision: str | None = "20261114_0004"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "consumer_addresses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("recipient_name", sa.String(80), nullable=False),
        sa.Column("recipient_phone", sa.String(32), nullable=False),
        sa.Column("province", sa.String(80), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("district", sa.String(80), nullable=False),
        sa.Column("detail", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("char_length(recipient_name) BETWEEN 1 AND 80", name="ck_addresses_recipient"),
    )
    op.create_index("ix_consumer_addresses_user_created", "consumer_addresses", ["user_id", "created_at"])
    op.create_index("uq_consumer_one_default_address", "consumer_addresses", ["user_id"], unique=True,
                    postgresql_where=sa.text("is_default = true"))

    op.create_table(
        "consumer_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending_payment", nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recipient_name", sa.String(80), nullable=False),
        sa.Column("recipient_phone", sa.String(32), nullable=False),
        sa.Column("province", sa.String(80), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("district", sa.String(80), nullable=False),
        sa.Column("address_detail", sa.String(255), nullable=False),
        sa.Column("buyer_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "client_request_id", name="uq_consumer_order_idempotency"),
        sa.CheckConstraint("status IN ('pending_payment','cancelled','expired','paid')", name="ck_consumer_order_status"),
        sa.CheckConstraint("total_amount >= 0", name="ck_consumer_order_total"),
    )
    op.create_index("ix_consumer_orders_user_created", "consumer_orders", ["user_id", "created_at"])
    op.create_index("ix_consumer_orders_status_expires", "consumer_orders", ["status", "expires_at"])

    op.create_table(
        "merchant_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("consumer_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("store_name_snapshot", sa.String(150), nullable=False),
        sa.Column("status", sa.String(30), server_default="pending_payment", nullable=False),
        sa.Column("subtotal_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("consumer_order_id", "store_id", name="uq_merchant_order_parent_store"),
        sa.CheckConstraint("status IN ('pending_payment','cancelled','expired','awaiting_fulfillment','shipped','completed')", name="ck_merchant_order_status"),
        sa.CheckConstraint("subtotal_amount >= 0", name="ck_merchant_order_subtotal"),
    )
    op.create_index("ix_merchant_orders_store_created", "merchant_orders", ["store_id", "created_at"])
    op.create_table(
        "order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("merchant_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_name_snapshot", sa.String(150), nullable=False),
        sa.Column("product_sku_snapshot", sa.String(64), nullable=False),
        sa.Column("unit_snapshot", sa.String(32), nullable=False),
        sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("merchant_order_id", "product_id", name="uq_order_item_product"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_quantity"),
        sa.CheckConstraint("unit_price >= 0 AND line_total >= 0", name="ck_order_item_price"),
    )
    op.create_index("ix_order_items_product", "order_items", ["product_id"])


def downgrade() -> None:
    op.drop_index("ix_order_items_product", table_name="order_items")
    op.drop_table("order_items")
    op.drop_index("ix_merchant_orders_store_created", table_name="merchant_orders")
    op.drop_table("merchant_orders")
    op.drop_index("ix_consumer_orders_status_expires", table_name="consumer_orders")
    op.drop_index("ix_consumer_orders_user_created", table_name="consumer_orders")
    op.drop_table("consumer_orders")
    op.drop_index("uq_consumer_one_default_address", table_name="consumer_addresses")
    op.drop_index("ix_consumer_addresses_user_created", table_name="consumer_addresses")
    op.drop_table("consumer_addresses")
