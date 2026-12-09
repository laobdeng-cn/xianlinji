"""Verified-purchase product reviews and bounded upload slots."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261201_0042"
down_revision = "20261201_0041"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_reviews",
        sa.Column("order_item_id", sa.Uuid(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("service", JSONB(), nullable=False),
        sa.Column("comment", sa.String(500), nullable=False),
        sa.Column("tags", JSONB(), nullable=False),
        sa.Column("image_slots", JSONB(), nullable=False),
        sa.Column("anonymous", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("moderation_note", sa.String(300)),
        sa.Column("moderated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("reply", sa.String(500)),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("score BETWEEN 1 AND 5 AND status IN ('pending','published','hidden')", name="ck_consumer_review_status"),
    )
    op.create_index("ix_consumer_reviews_status_created", "consumer_reviews", ["status", "created_at"])
    op.create_table(
        "consumer_review_images",
        sa.Column("order_item_id", sa.Uuid(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("slot", sa.Integer(), primary_key=True),
        sa.Column("storage_key", sa.String(60), nullable=False),
        sa.CheckConstraint("slot BETWEEN 0 AND 3", name="ck_consumer_review_image_slot"),
    )


def downgrade():
    op.drop_table("consumer_review_images")
    op.drop_table("consumer_reviews")
