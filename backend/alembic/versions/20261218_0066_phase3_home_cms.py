"""Phase 3: Home CMS banners and storefront settings (hot searches, private club banner copy)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261218_0066"
down_revision = "20261218_0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "storefront_banners",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("kicker", sa.String(32), nullable=False, server_default="时令鲜采"),
        sa.Column("title", sa.String(60), nullable=False),
        sa.Column("headline", sa.String(80), nullable=False, server_default=""),
        sa.Column("caption", sa.String(160), nullable=False, server_default=""),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("image_storage_key", sa.String(90), nullable=True),
        sa.Column("link_type", sa.String(24), nullable=False, server_default="category"),
        sa.Column("link_target", sa.String(120), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("link_type IN ('category','product','live','membership','none')", name="ck_storefront_banners_link_type"),
    )
    op.create_index("ix_storefront_banners_active_sort", "storefront_banners", ["is_active", "sort_order", "created_at"])

    op.create_table(
        "storefront_configs",
        sa.Column("key", sa.String(48), primary_key=True, nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("storefront_configs")
    op.drop_index("ix_storefront_banners_active_sort", table_name="storefront_banners")
    op.drop_table("storefront_banners")
