"""Phase 5 P1: Stored-value wallet tiers/ledger, seasonal subscription plans, and corporate redemption cards."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0068"
down_revision = "20261219_0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Stored-value recharge tiers
    op.create_table(
        "stored_value_tiers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("pay_cents", sa.Integer(), nullable=False),
        sa.Column("bonus_cents", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("perk_note", sa.String(length=160), nullable=False, server_default=sa.text("''")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("pay_cents > 0 AND bonus_cents >= 0", name="ck_stored_value_tiers_amounts"),
    )

    # 2. Consumer stored-value wallet accounts & ledger
    op.create_table(
        "consumer_wallet_accounts",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("balance_cents", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("principal_cents", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("bonus_cents", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("balance_cents >= 0 AND principal_cents >= 0 AND bonus_cents >= 0", name="ck_wallet_non_negative"),
    )
    op.create_table(
        "consumer_wallet_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("delta_cents", sa.Integer(), nullable=False),
        sa.Column("balance_after_cents", sa.Integer(), nullable=False),
        sa.Column("reference_id", sa.String(length=80), nullable=True),
        sa.Column("note", sa.String(length=200), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("kind IN ('topup', 'topup_bonus', 'consume', 'refund', 'admin_adjust')", name="ck_wallet_ledger_kind"),
    )
    op.create_index("ix_wallet_ledger_user_created", "consumer_wallet_ledger", ["user_id", "created_at"])

    # 3. Seasonal subscription plans & consumer subscriptions
    op.create_table(
        "subscription_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("subtitle", sa.String(length=180), nullable=False, server_default=sa.text("''")),
        sa.Column("cadence_days", sa.Integer(), nullable=False, server_default=sa.text("7")),
        sa.Column("total_cycles", sa.Integer(), nullable=False, server_default=sa.text("4")),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("unit_desc", sa.String(length=120), nullable=False, server_default=sa.text("''")),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("cadence_days >= 1 AND total_cycles >= 1 AND price_cents > 0", name="ck_sub_plans_valid"),
    )
    op.create_table(
        "consumer_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("plan_title", sa.String(length=100), nullable=False),
        sa.Column("cadence_days", sa.Integer(), nullable=False),
        sa.Column("total_cycles", sa.Integer(), nullable=False),
        sa.Column("delivered_cycles", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("skipped_cycles", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("paid_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'active'")),
        sa.Column("next_delivery_date", sa.Date(), nullable=False),
        sa.Column("recipient_name", sa.String(length=64), nullable=False),
        sa.Column("recipient_phone", sa.String(length=32), nullable=False),
        sa.Column("recipient_address", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('active', 'paused', 'completed', 'cancelled')", name="ck_consumer_subs_status"),
    )
    op.create_index("ix_consumer_subs_user_created", "consumer_subscriptions", ["user_id", "created_at"])

    # 4. Corporate B2B2C electronic redemption cards (提货卡)
    op.create_table(
        "redemption_cards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("batch_name", sa.String(length=100), nullable=False),
        sa.Column("card_code", sa.String(length=24), nullable=False, unique=True),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_spec_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("product_specs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_name", sa.String(length=150), nullable=False),
        sa.Column("spec_label", sa.String(length=80), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'unused'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recipient_name", sa.String(length=64), nullable=True),
        sa.Column("recipient_phone", sa.String(length=32), nullable=True),
        sa.Column("recipient_address", sa.String(length=255), nullable=True),
        sa.Column("membership_auto_granted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="ck_redemption_cards_qty"),
        sa.CheckConstraint("status IN ('unused', 'redeemed', 'voided')", name="ck_redemption_cards_status"),
    )
    op.create_index("ix_redemption_cards_batch", "redemption_cards", ["batch_name", "status"])


def downgrade() -> None:
    op.drop_index("ix_redemption_cards_batch", table_name="redemption_cards")
    op.drop_table("redemption_cards")
    op.drop_index("ix_consumer_subs_user_created", table_name="consumer_subscriptions")
    op.drop_table("consumer_subscriptions")
    op.drop_table("subscription_plans")
    op.drop_index("ix_wallet_ledger_user_created", table_name="consumer_wallet_ledger")
    op.drop_table("consumer_wallet_ledger")
    op.drop_table("consumer_wallet_accounts")
    op.drop_table("stored_value_tiers")
