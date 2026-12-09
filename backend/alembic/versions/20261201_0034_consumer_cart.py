"""Store account cart lines and deduplicate guest imports."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0034"
down_revision = "20261201_0033"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_cart_lines",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_consumer_cart_quantity"),
    )
    op.create_table(
        "consumer_cart_merges",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("consumer_cart_merges")
    op.drop_table("consumer_cart_lines")
