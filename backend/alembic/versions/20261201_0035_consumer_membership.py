"""Account membership activation and expiry."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0035"
down_revision = "20261201_0034"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_memberships",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("expires_at > activated_at", name="ck_membership_period"),
    )


def downgrade():
    op.drop_table("consumer_memberships")
