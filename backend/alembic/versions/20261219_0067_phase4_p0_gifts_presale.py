"""Phase 4 P0: Gift orders (送给好友) and seasonal solar-term pre-sale calendar & reminders."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0067"
down_revision = "20261218_0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Seasonal pre-sale columns on products
    op.add_column("products", sa.Column("is_presale", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("products", sa.Column("solar_term", sa.String(length=32), nullable=True))
    op.add_column("products", sa.Column("presale_ship_date", sa.Date(), nullable=True))
    op.add_column("products", sa.Column("presale_limit", sa.Integer(), nullable=True))
    op.add_column("products", sa.Column("presale_sold_count", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.create_check_constraint("ck_products_presale_limit", "products", "presale_limit IS NULL OR presale_limit > 0")
    op.create_check_constraint("ck_products_presale_sold", "products", "presale_sold_count >= 0")
    op.create_index("ix_products_presale_ship_date", "products", ["is_presale", "presale_ship_date"])

    # 2. Pre-sale harvest/launch reminders
    op.create_table(
        "presale_reminders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "product_id", name="uq_presale_reminders_user_product"),
    )
    op.create_index("ix_presale_reminders_product_id", "presale_reminders", ["product_id"])

    # 3. Private-domain social gifting orders ("送给好友")
    op.create_table(
        "gift_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("gift_code", sa.String(length=24), nullable=False, unique=True),
        sa.Column("sender_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sender_name", sa.String(length=64), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_spec_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("product_specs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_name", sa.String(length=150), nullable=False),
        sa.Column("spec_label", sa.String(length=80), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("unit_price_cents", sa.Integer(), nullable=False),
        sa.Column("total_cents", sa.Integer(), nullable=False),
        sa.Column("blessing_text", sa.String(length=200), nullable=False, server_default=sa.text("'山野好味，与君同享'")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'pending_claim'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recipient_name", sa.String(length=64), nullable=True),
        sa.Column("recipient_phone", sa.String(length=32), nullable=True),
        sa.Column("recipient_province", sa.String(length=64), nullable=True),
        sa.Column("recipient_city", sa.String(length=64), nullable=True),
        sa.Column("recipient_district", sa.String(length=64), nullable=True),
        sa.Column("recipient_address_line", sa.String(length=255), nullable=True),
        sa.Column("membership_auto_granted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="ck_gift_orders_quantity"),
        sa.CheckConstraint("unit_price_cents >= 0 AND total_cents >= 0", name="ck_gift_orders_amounts"),
        sa.CheckConstraint("status IN ('pending_claim', 'claimed', 'expired', 'cancelled')", name="ck_gift_orders_status"),
    )
    op.create_index("ix_gift_orders_sender_created", "gift_orders", ["sender_user_id", "created_at"])
    op.create_index("ix_gift_orders_claimer_created", "gift_orders", ["claimed_by_user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_gift_orders_claimer_created", table_name="gift_orders")
    op.drop_index("ix_gift_orders_sender_created", table_name="gift_orders")
    op.drop_table("gift_orders")
    op.drop_index("ix_presale_reminders_product_id", table_name="presale_reminders")
    op.drop_table("presale_reminders")
    op.drop_index("ix_products_presale_ship_date", table_name="products")
    op.drop_constraint("ck_products_presale_sold", "products", type_="check")
    op.drop_constraint("ck_products_presale_limit", "products", type_="check")
    op.drop_column("products", "presale_sold_count")
    op.drop_column("products", "presale_limit")
    op.drop_column("products", "presale_ship_date")
    op.drop_column("products", "solar_term")
    op.drop_column("products", "is_presale")
