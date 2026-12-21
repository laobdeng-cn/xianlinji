"""Round 3: multi-spec cart PK, pickup reservation SKU/expiry/idempotency, subscription idempotency.

Revision ID: 20261220_0076
Revises: 20261220_0075
Create Date: 2026-12-20 16:20:00
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261220_0076"
down_revision = "20261220_0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. ConsumerCartLine: allow multiple distinct specs of the same product in one cart
    op.add_column(
        "consumer_cart_lines",
        sa.Column("spec_key", sa.String(36), nullable=False, server_default=""),
    )
    op.execute("UPDATE consumer_cart_lines SET spec_key = COALESCE(spec_id::text, '')")
    op.drop_constraint("consumer_cart_lines_pkey", "consumer_cart_lines", type_="primary")
    op.create_primary_key(
        "consumer_cart_lines_pkey",
        "consumer_cart_lines",
        ["user_id", "product_id", "spec_key"],
    )

    # 2. PickupReservation: bind exact SKU, expiration timestamp, idempotent client_request_id, expired status
    op.add_column(
        "pickup_reservations",
        sa.Column(
            "product_spec_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("product_specs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "pickup_reservations",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "pickup_reservations",
        sa.Column("client_request_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.drop_constraint("ck_pickup_reservations_status", "pickup_reservations", type_="check")
    op.create_check_constraint(
        "ck_pickup_reservations_status",
        "pickup_reservations",
        "status IN ('reserved','picked_up','cancelled','expired')",
    )
    op.create_index(
        "uq_pickup_reservations_user_req",
        "pickup_reservations",
        ["user_id", "client_request_id"],
        unique=True,
        postgresql_where=sa.text("client_request_id IS NOT NULL"),
    )
    op.create_index(
        "ix_pickup_reservations_status_expires",
        "pickup_reservations",
        ["status", "expires_at"],
    )

    # 3. ConsumerSubscription: idempotent client_request_id
    op.add_column(
        "consumer_subscriptions",
        sa.Column("client_request_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index(
        "uq_consumer_subs_user_req",
        "consumer_subscriptions",
        ["user_id", "client_request_id"],
        unique=True,
        postgresql_where=sa.text("client_request_id IS NOT NULL"),
    )

    # 4. OrderItem: allow multiple distinct specs of the same product inside one MerchantOrder
    op.drop_constraint("uq_order_item_product", "order_items", type_="unique")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_order_item_product_spec
        ON order_items (
            merchant_order_id,
            product_id,
            COALESCE(spec_id, '00000000-0000-0000-0000-000000000000'::uuid)
        )
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    dup_order_items = bind.execute(
        sa.text(
            """
            SELECT COUNT(*) FROM (
                SELECT merchant_order_id, product_id
                FROM order_items
                GROUP BY merchant_order_id, product_id
                HAVING COUNT(*) > 1
            ) t
            """
        )
    ).scalar() or 0
    if dup_order_items > 0:
        raise RuntimeError(
            f"检测到 {dup_order_items} 组同商品多规格订单明细，禁止执行 0076 破坏性降级；"
            "请先归档数据或采用保留新库结构的兼容应用回退策略。"
        )
    dup_cart_lines = bind.execute(
        sa.text(
            """
            SELECT COUNT(*) FROM (
                SELECT user_id, product_id
                FROM consumer_cart_lines
                GROUP BY user_id, product_id
                HAVING COUNT(*) > 1
            ) t
            """
        )
    ).scalar() or 0
    if dup_cart_lines > 0:
        raise RuntimeError(
            f"检测到 {dup_cart_lines} 组同商品多规格购物车记录，禁止静默删除降级；"
            "请先导出或人工清理多规格购物车行后再执行降级。"
        )

    op.execute("DROP INDEX IF EXISTS uq_order_item_product_spec")
    op.create_unique_constraint("uq_order_item_product", "order_items", ["merchant_order_id", "product_id"])

    op.drop_index("uq_consumer_subs_user_req", table_name="consumer_subscriptions")
    op.drop_column("consumer_subscriptions", "client_request_id")

    op.drop_index("ix_pickup_reservations_status_expires", table_name="pickup_reservations")
    op.drop_index("uq_pickup_reservations_user_req", table_name="pickup_reservations")
    op.execute("UPDATE pickup_reservations SET status = 'cancelled' WHERE status = 'expired'")
    op.drop_constraint("ck_pickup_reservations_status", "pickup_reservations", type_="check")
    op.create_check_constraint(
        "ck_pickup_reservations_status",
        "pickup_reservations",
        "status IN ('reserved','picked_up','cancelled')",
    )
    op.drop_column("pickup_reservations", "client_request_id")
    op.drop_column("pickup_reservations", "expires_at")
    op.drop_column("pickup_reservations", "product_spec_id")

    op.drop_constraint("consumer_cart_lines_pkey", "consumer_cart_lines", type_="primary")
    op.create_primary_key(
        "consumer_cart_lines_pkey",
        "consumer_cart_lines",
        ["user_id", "product_id"],
    )
    op.drop_column("consumer_cart_lines", "spec_key")
