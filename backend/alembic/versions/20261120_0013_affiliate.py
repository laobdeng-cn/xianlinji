"""Add approved affiliate profiles, product links and commission accounting."""

import sqlalchemy as sa
from alembic import op

revision = "20261120_0013"
down_revision = "20261119_0012"
branch_labels = None
depends_on = None


def timestamps():
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def upgrade() -> None:
    op.create_table(
        "affiliate_profiles",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("review_note", sa.String(500)),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        *timestamps(),
        sa.CheckConstraint("status IN ('pending','approved','rejected','disabled')", name="ck_affiliate_profile_status"),
    )
    op.create_index("ix_affiliate_profiles_status_created", "affiliate_profiles", ["status", "created_at"])
    op.create_table(
        "affiliate_rates",
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("rate_bps", sa.Integer(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("rate_bps BETWEEN 0 AND 10000", name="ck_affiliate_rate_bounds"),
    )
    op.create_table(
        "affiliate_links",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("promoter_id", sa.Uuid(), sa.ForeignKey("affiliate_profiles.user_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("promoter_id", "product_id", name="uq_affiliate_link_promoter_product"),
    )
    op.create_table(
        "affiliate_attributions",
        sa.Column("order_item_id", sa.Uuid(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("link_id", sa.Uuid(), sa.ForeignKey("affiliate_links.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("rate_bps", sa.Integer(), nullable=False),
        sa.Column("commission_cents", sa.BigInteger(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("rate_bps BETWEEN 1 AND 10000", name="ck_affiliate_attribution_rate"),
        sa.CheckConstraint("commission_cents >= 0", name="ck_affiliate_attribution_amount"),
    )
    op.create_index("ix_affiliate_attributions_link", "affiliate_attributions", ["link_id"])
    op.create_table(
        "affiliate_ledger_entries",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("order_item_id", sa.Uuid(),
                  sa.ForeignKey("affiliate_attributions.order_item_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("order_item_id", "kind", name="uq_affiliate_ledger_item_kind"),
        sa.CheckConstraint("(kind = 'earned' AND amount_cents > 0) OR (kind = 'reversed' AND amount_cents < 0)",
                           name="ck_affiliate_ledger_kind_amount"),
    )


def downgrade() -> None:
    op.drop_table("affiliate_ledger_entries")
    op.drop_table("affiliate_attributions")
    op.drop_table("affiliate_links")
    op.drop_table("affiliate_rates")
    op.drop_table("affiliate_profiles")
