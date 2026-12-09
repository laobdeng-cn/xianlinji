"""Return-and-refund cases retain the approved shipping address and waybill."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261201_0038"
down_revision = "20261201_0037"
branch_labels = None
depends_on = None

TABLE = "after_sale_requests"
BASE_STATUS = "status IN ('requested','approved_pending_refund','rejected')"


def upgrade():
    op.add_column(TABLE, sa.Column("kind", sa.String(20), server_default="refund_only", nullable=False))
    op.add_column(TABLE, sa.Column("return_address", JSONB()))
    op.add_column(TABLE, sa.Column("return_carrier", sa.String(50)))
    op.add_column(TABLE, sa.Column("return_tracking_number", sa.String(50)))
    op.drop_constraint("ck_after_sale_status", TABLE, type_="check")
    op.create_check_constraint("ck_after_sale_status", TABLE, BASE_STATUS +
                               " OR (kind = 'return_refund' AND status IN ('awaiting_return','return_in_transit','return_received'))")
    op.create_check_constraint("ck_after_sale_kind", TABLE, "kind IN ('refund_only','return_refund')")


def downgrade():
    op.drop_constraint("ck_after_sale_kind", TABLE, type_="check")
    op.drop_constraint("ck_after_sale_status", TABLE, type_="check")
    op.create_check_constraint("ck_after_sale_status", TABLE, BASE_STATUS)
    for name in ("return_tracking_number", "return_carrier", "return_address", "kind"):
        op.drop_column(TABLE, name)
