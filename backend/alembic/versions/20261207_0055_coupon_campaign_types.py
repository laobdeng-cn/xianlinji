"""Extend coupon campaigns with discount rates, store/category scopes, and new-user rules."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_0055"
down_revision = "20261202_0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_coupon_campaign_rules", "coupon_campaigns", type_="check")
    op.add_column("coupon_campaigns", sa.Column("coupon_kind", sa.String(16), nullable=False, server_default="reduction"))
    op.add_column("coupon_campaigns", sa.Column("scope_type", sa.String(16), nullable=False, server_default="all"))
    op.add_column("coupon_campaigns", sa.Column(
        "store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=True,
    ))
    op.add_column("coupon_campaigns", sa.Column(
        "category_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True,
    ))
    op.add_column("coupon_campaigns", sa.Column("discount_bps", sa.Integer(), nullable=True))
    op.add_column("coupon_campaigns", sa.Column("max_discount_cents", sa.Integer(), nullable=True))
    op.add_column("coupon_campaigns", sa.Column("new_user_only", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("coupon_campaigns", "discount_cents", server_default="0")
    op.create_check_constraint(
        "ck_coupon_campaign_rules",
        "coupon_campaigns",
        "quantity_limit > 0 AND minimum_cents > 1 AND ends_at > starts_at AND ("
        "(discount_bps IS NULL AND discount_cents > 0 AND minimum_cents > discount_cents AND max_discount_cents IS NULL) OR "
        "(discount_bps BETWEEN 100 AND 9900 AND discount_cents = 0 AND max_discount_cents > 0))",
    )
    op.create_check_constraint(
        "ck_coupon_campaign_kind",
        "coupon_campaigns",
        "coupon_kind IN ('reduction','discount','new','shop')",
    )
    op.create_check_constraint(
        "ck_coupon_campaign_scope",
        "coupon_campaigns",
        "(scope_type = 'all' AND store_id IS NULL AND category_id IS NULL) OR "
        "(scope_type = 'store' AND store_id IS NOT NULL AND category_id IS NULL) OR "
        "(scope_type = 'category' AND category_id IS NOT NULL AND store_id IS NULL)",
    )
    op.create_index("ix_coupon_campaigns_store_id", "coupon_campaigns", ["store_id"])
    op.create_index("ix_coupon_campaigns_category_id", "coupon_campaigns", ["category_id"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM coupon_campaigns WHERE coupon_kind != 'reduction' OR scope_type != 'all' OR discount_bps IS NOT NULL OR new_user_only)"
    )):
        raise RuntimeError("Extended coupon campaigns must be removed before rolling back 20261207_0055.")
    op.drop_index("ix_coupon_campaigns_category_id", table_name="coupon_campaigns")
    op.drop_index("ix_coupon_campaigns_store_id", table_name="coupon_campaigns")
    op.drop_constraint("ck_coupon_campaign_scope", "coupon_campaigns", type_="check")
    op.drop_constraint("ck_coupon_campaign_kind", "coupon_campaigns", type_="check")
    op.drop_constraint("ck_coupon_campaign_rules", "coupon_campaigns", type_="check")
    op.alter_column("coupon_campaigns", "discount_cents", server_default=None)
    op.drop_column("coupon_campaigns", "new_user_only")
    op.drop_column("coupon_campaigns", "max_discount_cents")
    op.drop_column("coupon_campaigns", "discount_bps")
    op.drop_column("coupon_campaigns", "category_id")
    op.drop_column("coupon_campaigns", "store_id")
    op.drop_column("coupon_campaigns", "scope_type")
    op.drop_column("coupon_campaigns", "coupon_kind")
    op.create_check_constraint(
        "ck_coupon_campaign_rules",
        "coupon_campaigns",
        "quantity_limit > 0 AND minimum_cents > discount_cents AND discount_cents > 0 AND ends_at > starts_at",
    )
