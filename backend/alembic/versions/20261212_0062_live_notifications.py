"""Durable live notification cursors and order/follower access paths."""

import sqlalchemy as sa
from alembic import op

revision = "20261212_0062"
down_revision = "20261212_0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_notification_jobs",
        sa.Column("session_id", sa.UUID(), sa.ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("store_name", sa.String(20), nullable=False),
        sa.Column("title", sa.String(20), nullable=False),
        sa.Column("last_user_id", sa.UUID()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_library_target_user_kind", "consumer_library_entries", ["target_id", "user_id", "kind"])
    op.create_index("ix_carrier_events_latest", "carrier_events", ["merchant_order_id", "occurred_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_carrier_events_latest", table_name="carrier_events")
    op.drop_index("ix_library_target_user_kind", table_name="consumer_library_entries")
    op.drop_table("live_notification_jobs")
