"""Allow verified phone sign-in and revoke consumer sessions after phone changes."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0053"
down_revision = "20261202_0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("consumer_phone_verified_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("consumer_session_version", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "consumer_phone_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Uuid()),
        sa.Column("session_version", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(12), nullable=False),
        sa.Column("phone_digest", sa.String(64), nullable=False),
        sa.Column("code_digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_consumer_phone_challenges_expires_at", "consumer_phone_challenges", ["expires_at"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM users WHERE consumer_session_version > 0)")):
        raise RuntimeError("Consumer session revocations must be preserved before rollback.")
    op.drop_table("consumer_phone_challenges")
    op.drop_column("users", "consumer_session_version")
    op.drop_column("users", "consumer_phone_verified_at")
