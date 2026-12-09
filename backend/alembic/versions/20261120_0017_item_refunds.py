"""Add item-level after-sales and link commission reversals to the refund case."""

from alembic import op
import sqlalchemy as sa

revision = "20261120_0017"
down_revision = "20261120_0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("after_sale_requests", sa.Column("client_request_id", sa.Uuid()))
    op.create_unique_constraint("uq_after_sale_child_request", "after_sale_requests",
                                ["merchant_order_id", "client_request_id"])
    op.drop_constraint("uq_after_sale_merchant_order", "after_sale_requests", type_="unique")
    op.create_table(
        "after_sale_items",
        sa.Column("request_id", sa.Uuid(), sa.ForeignKey("after_sale_requests.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("order_item_id", sa.Uuid(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_after_sale_item_quantity"),
        sa.CheckConstraint("amount >= 0", name="ck_after_sale_item_amount"),
    )
    op.create_index("ix_after_sale_items_order_item", "after_sale_items", ["order_item_id"])
    op.create_index("ix_refund_records_consumer_order", "refund_records", ["consumer_order_id"])

    op.add_column("order_items", sa.Column("shipped_quantity", sa.Integer()))
    op.create_check_constraint("ck_order_item_shipped_quantity", "order_items",
                               "shipped_quantity BETWEEN 0 AND quantity")

    op.add_column("affiliate_ledger_entries", sa.Column("after_sale_request_id", sa.Uuid()))
    op.create_foreign_key("fk_affiliate_ledger_after_sale", "affiliate_ledger_entries", "after_sale_requests",
                          ["after_sale_request_id"], ["id"], ondelete="RESTRICT")
    op.drop_constraint("uq_affiliate_ledger_item_kind", "affiliate_ledger_entries", type_="unique")
    op.create_index("uq_affiliate_ledger_item_kind", "affiliate_ledger_entries", ["order_item_id", "kind"],
                    unique=True, postgresql_where=sa.text("after_sale_request_id IS NULL"))
    op.create_unique_constraint("uq_affiliate_ledger_refund", "affiliate_ledger_entries",
                                ["order_item_id", "after_sale_request_id"])
    op.drop_constraint("ck_affiliate_ledger_kind_amount", "affiliate_ledger_entries", type_="check")
    op.create_check_constraint("ck_affiliate_ledger_kind_amount", "affiliate_ledger_entries",
                               "(kind = 'earned' AND amount_cents > 0 AND after_sale_request_id IS NULL) "
                               "OR (kind = 'reversed' AND amount_cents < 0)")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT EXISTS(SELECT 1 FROM after_sale_items)")) or connection.scalar(sa.text(
        "SELECT EXISTS(SELECT 1 FROM after_sale_requests GROUP BY merchant_order_id HAVING count(*) > 1)"
    )):
        raise RuntimeError("After-sales data must be preserved. Apply a forward migration.")
    op.drop_constraint("ck_affiliate_ledger_kind_amount", "affiliate_ledger_entries", type_="check")
    op.create_check_constraint("ck_affiliate_ledger_kind_amount", "affiliate_ledger_entries",
                               "(kind = 'earned' AND amount_cents > 0) OR (kind = 'reversed' AND amount_cents < 0)")
    op.drop_constraint("uq_affiliate_ledger_refund", "affiliate_ledger_entries", type_="unique")
    op.drop_index("uq_affiliate_ledger_item_kind", table_name="affiliate_ledger_entries")
    op.create_unique_constraint("uq_affiliate_ledger_item_kind", "affiliate_ledger_entries", ["order_item_id", "kind"])
    op.drop_constraint("fk_affiliate_ledger_after_sale", "affiliate_ledger_entries", type_="foreignkey")
    op.drop_column("affiliate_ledger_entries", "after_sale_request_id")
    op.drop_constraint("ck_order_item_shipped_quantity", "order_items", type_="check")
    op.drop_column("order_items", "shipped_quantity")
    op.drop_index("ix_refund_records_consumer_order", table_name="refund_records")
    op.drop_table("after_sale_items")
    op.create_unique_constraint("uq_after_sale_merchant_order", "after_sale_requests", ["merchant_order_id"])
    op.drop_constraint("uq_after_sale_child_request", "after_sale_requests", type_="unique")
    op.drop_column("after_sale_requests", "client_request_id")
