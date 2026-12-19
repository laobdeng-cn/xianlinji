"""Phase 6 P2: Local pickup points, pickup reservations, and group procurement inquiries."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0069"
down_revision = "20261219_0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pickup_points",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("district", sa.String(64), nullable=False, server_default=""),
        sa.Column("address", sa.String(255), nullable=False),
        sa.Column("pickup_hours", sa.String(120), nullable=False, server_default="每周三、周六 17:30-19:30"),
        sa.Column("contact_name", sa.String(64), nullable=False, server_default=""),
        sa.Column("contact_phone", sa.String(32), nullable=False, server_default=""),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pickup_points_active_sort", "pickup_points", ["is_active", "sort_order"])

    op.create_table(
        "pickup_reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pickup_point_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("pickup_points.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_name_snapshot", sa.String(150), nullable=False),
        sa.Column("unit_price_cents", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_cents", sa.Integer(), nullable=False),
        sa.Column("pickup_code", sa.String(24), nullable=False),
        sa.Column("pickup_date", sa.Date(), nullable=False),
        sa.Column("contact_name", sa.String(64), nullable=False),
        sa.Column("contact_phone", sa.String(32), nullable=False),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="reserved"),
        sa.Column("picked_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("pickup_code", name="uq_pickup_reservations_code"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name="ck_pickup_reservations_qty"),
        sa.CheckConstraint("unit_price_cents >= 0 AND total_cents >= 0", name="ck_pickup_reservations_amt"),
        sa.CheckConstraint("status IN ('reserved','picked_up','cancelled')", name="ck_pickup_reservations_status"),
    )
    op.create_index("ix_pickup_reservations_user_created", "pickup_reservations", ["user_id", "created_at"])
    op.create_index("ix_pickup_reservations_point_status", "pickup_reservations", ["pickup_point_id", "status"])

    op.create_table(
        "group_procurement_inquiries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("org_name", sa.String(120), nullable=False),
        sa.Column("contact_name", sa.String(64), nullable=False),
        sa.Column("contact_phone", sa.String(32), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_name_snapshot", sa.String(150), nullable=False, server_default=""),
        sa.Column("expected_quantity", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("budget_note", sa.String(80), nullable=False, server_default=""),
        sa.Column("delivery_mode", sa.String(20), nullable=False, server_default="cards"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("admin_reply", sa.String(300), nullable=False, server_default=""),
        sa.Column("issued_batch_name", sa.String(100), nullable=True),
        sa.Column("issued_card_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("expected_quantity BETWEEN 1 AND 10000", name="ck_group_inquiries_qty"),
        sa.CheckConstraint("delivery_mode IN ('cards','pickup','delivery')", name="ck_group_inquiries_mode"),
        sa.CheckConstraint("status IN ('pending','quoted','issued','closed')", name="ck_group_inquiries_status"),
        sa.CheckConstraint("issued_card_count >= 0", name="ck_group_inquiries_cards"),
    )
    op.create_index("ix_group_inquiries_status_created", "group_procurement_inquiries", ["status", "created_at"])
    op.create_index("ix_group_inquiries_user_created", "group_procurement_inquiries", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_group_inquiries_user_created", table_name="group_procurement_inquiries")
    op.drop_index("ix_group_inquiries_status_created", table_name="group_procurement_inquiries")
    op.drop_table("group_procurement_inquiries")

    op.drop_index("ix_pickup_reservations_point_status", table_name="pickup_reservations")
    op.drop_index("ix_pickup_reservations_user_created", table_name="pickup_reservations")
    op.drop_table("pickup_reservations")

    op.drop_index("ix_pickup_points_active_sort", table_name="pickup_points")
    op.drop_table("pickup_points")
