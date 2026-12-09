"""Track revoked consumer tokens and versioned policies."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0032"
down_revision = "20261123_0031"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consumer_session_revocations",
        sa.Column("token_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_consumer_session_revocations_user_id", "consumer_session_revocations", ["user_id"])
    op.create_table(
        "consumer_policy_documents",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("version", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('terms','privacy')", name="ck_consumer_policy_kind"),
        sa.UniqueConstraint("kind", "effective_at", name="uq_consumer_policy_effective_at"),
    )
    op.create_table(
        "consumer_policy_consents",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("version", sa.String(64), primary_key=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["kind", "version"], ["consumer_policy_documents.kind", "consumer_policy_documents.version"],
                                name="fk_consumer_policy_consent_document"),
    )


def downgrade():
    op.drop_table("consumer_policy_consents")
    op.drop_table("consumer_policy_documents")
    op.drop_table("consumer_session_revocations")
