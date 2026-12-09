"""Single platform coupon claims and immutable checkout allocations."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0041"
down_revision = "20261201_0040"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "coupon_campaigns",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("minimum_cents", sa.Integer(), nullable=False),
        sa.Column("discount_cents", sa.Integer(), nullable=False),
        sa.Column("quantity_limit", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity_limit > 0 AND minimum_cents > discount_cents AND discount_cents > 0 AND ends_at > starts_at",
                           name="ck_coupon_campaign_rules"),
    )
    op.create_table(
        "coupon_claims",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("campaign_id", sa.Uuid(), sa.ForeignKey("coupon_campaigns.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(12), server_default="available", nullable=False),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("campaign_id", "user_id", name="uq_coupon_campaign_user"),
        sa.CheckConstraint("(status = 'available' AND order_id IS NULL) OR (status IN ('held','used') AND order_id IS NOT NULL)",
                           name="ck_coupon_claim_state"),
    )
    op.create_index("ix_coupon_claim_user_created", "coupon_claims", ["user_id", "created_at"])
    for table in ("consumer_orders", "merchant_orders", "order_items"):
        op.add_column(table, sa.Column("coupon_discount", sa.Integer(), server_default="0", nullable=False))
        op.create_check_constraint(f"ck_{table}_coupon_discount", table, "coupon_discount >= 0")


def downgrade():
    for table in ("order_items", "merchant_orders", "consumer_orders"):
        op.drop_constraint(f"ck_{table}_coupon_discount", table, type_="check")
        op.drop_column(table, "coupon_discount")
    op.drop_table("coupon_claims")
    op.drop_table("coupon_campaigns")
