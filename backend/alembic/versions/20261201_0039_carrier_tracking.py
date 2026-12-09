"""Store carrier milestones and follow-up timing per fulfillment package."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0039"
down_revision = "20261201_0038"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("logistics_events", "actor_user_id", nullable=True)
    for name in ("tracking_checked_at", "shipment_reminded_at", "receipt_due_at", "receipt_extended_at"):
        op.add_column("merchant_orders", sa.Column(name, sa.DateTime(timezone=True)))
    op.create_index("ix_merchant_orders_receipt_due", "merchant_orders", ["receipt_due_at"],
                    postgresql_where=sa.text("status = 'shipped' AND receipt_due_at IS NOT NULL"))
    op.create_table(
        "carrier_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("merchant_order_id", sa.Uuid(), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider_event_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("merchant_order_id", "provider_event_id", name="uq_carrier_package_event"),
    )


def downgrade():
    op.drop_table("carrier_events")
    op.drop_index("ix_merchant_orders_receipt_due", table_name="merchant_orders")
    for name in ("receipt_extended_at", "receipt_due_at", "shipment_reminded_at", "tracking_checked_at"):
        op.drop_column("merchant_orders", name)
    op.execute("UPDATE logistics_events AS event SET actor_user_id = orders.user_id FROM merchant_orders AS shop "
               "JOIN consumer_orders AS orders ON orders.id = shop.consumer_order_id "
               "WHERE event.merchant_order_id = shop.id AND event.actor_user_id IS NULL")
    op.alter_column("logistics_events", "actor_user_id", nullable=False)
