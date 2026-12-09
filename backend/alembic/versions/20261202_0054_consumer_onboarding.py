"""Scope consumer-submitted merchant applications to their original account."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0054"
down_revision = "20261202_0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("merchants", sa.Column("consumer_onboarding", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("uq_merchants_consumer_onboarding_owner", "merchants", ["owner_user_id"], unique=True,
                    postgresql_where=sa.text("consumer_onboarding"))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM merchants WHERE consumer_onboarding)")):
        raise RuntimeError("Consumer ownership of merchant applications must be preserved before rollback.")
    op.drop_index("uq_merchants_consumer_onboarding_owner", table_name="merchants")
    op.drop_column("merchants", "consumer_onboarding")
