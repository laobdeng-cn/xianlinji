"""Optional account profile fields and private avatar reference."""

from alembic import op
import sqlalchemy as sa

revision = "20261201_0043"
down_revision = "20261201_0042"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("profile_gender", sa.String(4)))
    op.add_column("users", sa.Column("profile_birthday", sa.Date()))
    op.add_column("users", sa.Column("profile_region", sa.String(100)))
    op.add_column("users", sa.Column("profile_bio", sa.String(120)))
    op.add_column("users", sa.Column("profile_avatar_key", sa.String(60)))


def downgrade():
    for name in ("profile_avatar_key", "profile_bio", "profile_region", "profile_birthday", "profile_gender"):
        op.drop_column("users", name)
