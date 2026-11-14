"""Product image storage and independent product review workflow.

Revision ID: 20261114_0004
Revises: 20261114_0003
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261114_0004"
down_revision: str | None = "20261114_0003"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("review_status", sa.String(20), nullable=False, server_default="unsubmitted"))
    op.add_column("products", sa.Column("review_note", sa.Text(), nullable=True))
    op.add_column("products", sa.Column("review_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("products", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("products", sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True))
    op.add_column("products", sa.Column("image_storage_key", sa.String(90), nullable=True))
    op.create_check_constraint("ck_products_review_status", "products", "review_status IN ('unsubmitted', 'pending', 'approved', 'rejected')")
    op.create_index("ix_products_review_status_submitted", "products", ["review_status", "review_submitted_at"])
    # Existing live catalog entries remain accessible; future listings require explicit moderation.
    op.execute("UPDATE products SET review_status = 'approved' WHERE status = 'on_sale'")
    op.create_table(
        "product_review_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_product_review_events_product_created", "product_review_events", ["product_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_product_review_events_product_created", table_name="product_review_events")
    op.drop_table("product_review_events")
    op.drop_index("ix_products_review_status_submitted", table_name="products")
    op.drop_constraint("ck_products_review_status", "products", type_="check")
    op.drop_column("products", "image_storage_key")
    op.drop_column("products", "reviewer_user_id")
    op.drop_column("products", "reviewed_at")
    op.drop_column("products", "review_submitted_at")
    op.drop_column("products", "review_note")
    op.drop_column("products", "review_status")
