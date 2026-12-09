"""Enable catalog region codes and regional storefront text and channels."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261201_0045"
down_revision = "20261201_0044"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("market_regions",
        sa.Column("code",sa.String(12),primary_key=True),
        sa.Column("province",sa.String(40),nullable=False), sa.Column("city",sa.String(40),nullable=False),
        sa.Column("district",sa.String(40),nullable=False), sa.Column("banner_title",sa.String(32)),
        sa.Column("banner_subtitle",sa.String(50)), sa.Column("category_ids",JSONB(),nullable=False),
        sa.Column("enabled",sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.UniqueConstraint("province","city","district",name="uq_market_region_names"),
    )


def downgrade():
    op.drop_table("market_regions")
