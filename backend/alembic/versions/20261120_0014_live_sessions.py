"""Add live session products and a nullable per-order-item live source."""

import sqlalchemy as sa
from alembic import op

revision = "20261120_0014"
down_revision = "20261120_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("store_id", sa.Uuid(), sa.ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("featured_product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('draft','scheduled','live','ended')", name="ck_live_session_status"),
    )
    op.create_index("ix_live_sessions_store_created", "live_sessions", ["store_id", "created_at"])
    op.create_index("ix_live_sessions_status_schedule", "live_sessions", ["status", "scheduled_at"])
    op.create_table(
        "live_session_products",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("live_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("session_id", "position", name="uq_live_session_product_position"),
        sa.CheckConstraint("position >= 0", name="ck_live_session_product_position"),
    )
    op.add_column("order_items", sa.Column("live_session_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_order_items_live_session", "order_items", "live_sessions",
                          ["live_session_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_order_items_live_session", "order_items", ["live_session_id"],
                    postgresql_where=sa.text("live_session_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_order_items_live_session", table_name="order_items")
    op.drop_constraint("fk_order_items_live_session", "order_items", type_="foreignkey")
    op.drop_column("order_items", "live_session_id")
    op.drop_table("live_session_products")
    op.drop_table("live_sessions")
