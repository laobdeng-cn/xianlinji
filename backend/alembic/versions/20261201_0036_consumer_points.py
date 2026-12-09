"""Point grants, expiry and redemption ledgers and order snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0036"
down_revision = "20261201_0035"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("consumer_orders", sa.Column("point_earning_eligible", sa.Boolean(), server_default=sa.false(), nullable=False))
    for table, name in (("consumer_orders", "points_applied"), ("merchant_orders", "points_discount"),
                        ("order_items", "points_discount"), ("after_sale_requests", "points_return")):
        op.add_column(table, sa.Column(name, sa.Integer(), server_default="0", nullable=False))
        op.create_check_constraint(f"ck_{table}_{name}", table, f"{name} >= 0")
    op.create_table(
        "consumer_point_grants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("merchant_order_id", sa.Uuid(), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued", sa.Integer(), nullable=False),
        sa.Column("reversed", sa.Integer(), nullable=False),
        sa.Column("forfeited", sa.Integer(), nullable=False),
        sa.Column("remaining", sa.Integer(), nullable=False),
        sa.CheckConstraint("issued >= 0 AND reversed >= 0 AND reversed <= issued", name="ck_point_grant_amounts"),
    )
    op.create_index("ix_point_grants_owner_expiry", "consumer_point_grants", ["user_id", "expires_at"])
    op.create_table(
        "consumer_point_uses",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("grant_id", sa.Uuid(), sa.ForeignKey("consumer_point_grants.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("returned", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0 AND returned BETWEEN 0 AND quantity", name="ck_point_use_amounts"),
    )
    op.create_table(
        "consumer_point_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("reference_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("consumer_orders.id", ondelete="RESTRICT")),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "reference_id", name="uq_point_event_reference"),
    )
    op.create_index("ix_point_events_owner_created", "consumer_point_events", ["user_id", "created_at", "id"])


def downgrade():
    for table in ("consumer_point_events", "consumer_point_uses", "consumer_point_grants"):
        op.drop_table(table)
    for table, name in (("after_sale_requests", "points_return"), ("order_items", "points_discount"),
                        ("merchant_orders", "points_discount"), ("consumer_orders", "points_applied")):
        op.drop_constraint(f"ck_{table}_{name}", table, type_="check")
        op.drop_column(table, name)
    op.drop_column("consumer_orders", "point_earning_eligible")
