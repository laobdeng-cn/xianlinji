"""Invoice title book and order-scoped manual issuance records."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0044"
down_revision = "20261201_0043"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_invoice_titles",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("tax_id", sa.String(32), nullable=False),
        sa.UniqueConstraint("user_id", "name", "tax_id", name="uq_consumer_invoice_title"),
    )
    op.create_table(
        "invoice_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("merchant_order_id", sa.Uuid(), sa.ForeignKey("merchant_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("title_kind", sa.String(12), nullable=False),
        sa.Column("title_name", sa.String(100), nullable=False),
        sa.Column("tax_id", sa.String(32), nullable=False),
        sa.Column("content", sa.String(12), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("invoice_number", sa.String(60), unique=True),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("failure", sa.String(300)),
        sa.Column("pdf_data", sa.LargeBinary()),
        sa.CheckConstraint("amount_cents > 0 AND status IN ('pending','issued','failed')", name="ck_invoice_request_state"),
        sa.UniqueConstraint("merchant_order_id", "client_request_id", name="uq_invoice_request_retry"),
    )
    op.create_index("uq_invoice_active_store_order", "invoice_requests", ["merchant_order_id"], unique=True,
                    postgresql_where=sa.text("status IN ('pending','issued')"))
    op.create_index("ix_invoice_status_requested", "invoice_requests", ["status", "requested_at"])


def downgrade():
    op.drop_table("invoice_requests")
    op.drop_table("consumer_invoice_titles")
