"""Track uncertain WeChat deliveries without automatic resends."""

from alembic import op

revision = "20261212_0061"
down_revision = "20261208_0060"
branch_labels = None
depends_on = None

TABLE = "wechat_subscribe_deliveries"
CHECK = "ck_wx_subscribe_delivery_status"


def upgrade() -> None:
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(
        CHECK, TABLE, "status IN ('queued','sent','failed','skipped_unconfigured','unconfirmed')"
    )
    op.execute(
        "UPDATE wechat_subscribe_deliveries SET last_error = 'legacy_wechat_error_redacted' "
        "WHERE last_error ILIKE '%secret=%' OR last_error ILIKE '%access_token=%'"
    )


def downgrade() -> None:
    op.execute("UPDATE wechat_subscribe_deliveries SET status = 'failed' WHERE status = 'unconfirmed'")
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(CHECK, TABLE, "status IN ('queued','sent','failed','skipped_unconfigured')")
