"""Add peak_viewer_count and total_view_count to live_sessions for live recap metrics."""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0070"
down_revision = "20261219_0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("live_sessions", sa.Column("peak_viewer_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("live_sessions", sa.Column("total_view_count", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("live_sessions", "total_view_count")
    op.drop_column("live_sessions", "peak_viewer_count")
