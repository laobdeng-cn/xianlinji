"""Reviewed product provenance and immutable fulfillment batch snapshots."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261201_0037"
down_revision = "20261201_0036"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_batches",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(48), nullable=False),
        sa.Column("origin", sa.String(160), nullable=False),
        sa.Column("growing", sa.Text(), nullable=False),
        sa.Column("harvested_on", sa.Date()),
        sa.Column("status", sa.String(16), server_default="draft", nullable=False),
        sa.Column("review_note", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("product_id", "code", name="uq_product_batch_code"),
        sa.CheckConstraint("status IN ('draft','pending','published','rejected','withdrawn')", name="ck_product_batch_status"),
    )
    op.create_index("ix_product_batches_status_updated", "product_batches", ["status", "updated_at"])
    op.create_table(
        "product_batch_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("product_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("note", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_batch_events_batch_created", "product_batch_events", ["batch_id", "created_at"])
    op.create_table(
        "order_item_batches",
        sa.Column("order_item_id", sa.Uuid(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("product_batches.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("trace", JSONB(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_order_item_batch_quantity"),
    )


def downgrade():
    op.drop_table("order_item_batches")
    op.drop_table("product_batch_events")
    op.drop_table("product_batches")
