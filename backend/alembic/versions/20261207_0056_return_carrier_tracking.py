"""Add return shipment carrier tracking events and throttle timestamp."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_0056"
down_revision = "20261207_0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("after_sale_requests", sa.Column("return_tracking_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "after_sale_return_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("after_sale_requests.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider_event_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("request_id", "provider_event_id", name="uq_after_sale_return_event"),
    )
    op.create_index("ix_after_sale_return_events_request", "after_sale_return_events", ["request_id", "occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_after_sale_return_events_request", table_name="after_sale_return_events")
    op.drop_table("after_sale_return_events")
    op.drop_column("after_sale_requests", "return_tracking_checked_at")
