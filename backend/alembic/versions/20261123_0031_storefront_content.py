"""Add store media and an ordered gallery to the existing product cover."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261123_0031"
down_revision = "20261122_0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stores", sa.Column("logo_storage_key", sa.String(90)))
    op.add_column("stores", sa.Column("cover_storage_key", sa.String(90)))
    op.add_column("products", sa.Column(
        "gallery_storage_keys", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb"),
    ))
    op.create_check_constraint(
        "ck_products_gallery_size", "products",
        "jsonb_typeof(gallery_storage_keys) = 'array' AND jsonb_array_length(gallery_storage_keys) <= 5",
    )


def downgrade() -> None:
    op.drop_constraint("ck_products_gallery_size", "products", type_="check")
    op.drop_column("products", "gallery_storage_keys")
    op.drop_column("stores", "cover_storage_key")
    op.drop_column("stores", "logo_storage_key")
