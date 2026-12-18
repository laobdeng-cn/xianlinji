"""Phase 2: product multi-SKU specs, free-shipping threshold + nationwide express delivery, and member concierge."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261218_0065"
down_revision = "20261218_0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_specs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("list_price", sa.Numeric(10, 2), nullable=True),
        sa.Column("stock_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("product_id", "sku", name="uq_product_specs_product_sku"),
        sa.CheckConstraint("price >= 0", name="ck_product_specs_price"),
        sa.CheckConstraint("list_price IS NULL OR list_price >= 0", name="ck_product_specs_list_price"),
        sa.CheckConstraint("stock_quantity >= 0", name="ck_product_specs_stock"),
    )
    op.create_index("ix_product_specs_product_sort", "product_specs", ["product_id", "sort_order", "created_at"])

    op.add_column("order_items", sa.Column("spec_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("order_items", sa.Column("spec_label_snapshot", sa.String(60), nullable=True))
    op.create_foreign_key(
        "fk_order_items_spec",
        "order_items",
        "product_specs",
        ["spec_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("consumer_cart_lines", sa.Column("spec_id", postgresql.UUID(as_uuid=True), nullable=True))

    op.add_column("delivery_rules", sa.Column("free_shipping_threshold", sa.Numeric(10, 2), nullable=True))
    op.add_column("delivery_rules", sa.Column("express_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("delivery_rules", sa.Column("express_fee", sa.Numeric(10, 2), nullable=False, server_default="0.00"))
    op.add_column("delivery_rules", sa.Column("express_free_threshold", sa.Numeric(10, 2), nullable=True))
    op.create_check_constraint(
        "ck_delivery_rule_free_threshold",
        "delivery_rules",
        "free_shipping_threshold IS NULL OR free_shipping_threshold >= 0",
    )
    op.create_check_constraint(
        "ck_delivery_rule_express_fee",
        "delivery_rules",
        "express_fee >= 0 AND (express_free_threshold IS NULL OR express_free_threshold >= 0)",
    )

    op.add_column("stores", sa.Column("concierge_name", sa.String(60), nullable=True))
    op.add_column("stores", sa.Column("concierge_wechat", sa.String(64), nullable=True))
    op.add_column("stores", sa.Column("concierge_phone", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("stores", "concierge_phone")
    op.drop_column("stores", "concierge_wechat")
    op.drop_column("stores", "concierge_name")

    op.drop_constraint("ck_delivery_rule_express_fee", "delivery_rules", type_="check")
    op.drop_constraint("ck_delivery_rule_free_threshold", "delivery_rules", type_="check")
    op.drop_column("delivery_rules", "express_free_threshold")
    op.drop_column("delivery_rules", "express_fee")
    op.drop_column("delivery_rules", "express_enabled")
    op.drop_column("delivery_rules", "free_shipping_threshold")

    op.drop_column("consumer_cart_lines", "spec_id")

    op.drop_constraint("fk_order_items_spec", "order_items", type_="foreignkey")
    op.drop_column("order_items", "spec_label_snapshot")
    op.drop_column("order_items", "spec_id")

    op.drop_index("ix_product_specs_product_sort", table_name="product_specs")
    op.drop_table("product_specs")
