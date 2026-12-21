"""Round 5 P0: RESTRICT delete on referenced product_specs FKs and backfill legacy pickup_reservations expires_at.

Revision ID: 20261221_0077
Revises: 20261220_0076
Create Date: 2026-12-21 19:45:00
"""

from alembic import op
import sqlalchemy as sa

revision = "20261221_0077"
down_revision = "20261220_0076"
branch_labels = None
depends_on = None


def _replace_spec_fk(table: str, column: str, new_ondelete: str, fk_name: str) -> None:
    bind = op.get_bind()
    existing_fks = bind.execute(
        sa.text(
            """
            SELECT con.conname
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
            JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
            JOIN pg_class ref ON ref.oid = con.confrelid
            JOIN pg_namespace ref_nsp ON ref_nsp.oid = ref.relnamespace
            WHERE con.contype = 'f'
              AND nsp.nspname = current_schema()
              AND ref_nsp.nspname = current_schema()
              AND rel.relname = :tbl
              AND ref.relname = 'product_specs'
              AND (
                SELECT array_agg(att.attname::text ORDER BY u.ord)
                FROM unnest(con.conkey) WITH ORDINALITY AS u(attnum, ord)
                JOIN pg_attribute att ON att.attrelid = rel.oid AND att.attnum = u.attnum
              ) = ARRAY[:col]::text[]
            """
        ),
        {"tbl": table, "col": column},
    ).scalars().all()
    for name in existing_fks:
        op.drop_constraint(name, table, type_="foreignkey")
    op.create_foreign_key(
        fk_name,
        table,
        "product_specs",
        [column],
        ["id"],
        ondelete=new_ondelete,
    )


def upgrade() -> None:
    # 1. Backfill expires_at on legacy reserved pickup_reservations so none can hold stock indefinitely.
    op.execute(
        """
        UPDATE pickup_reservations
        SET expires_at = GREATEST(
            created_at + INTERVAL '48 hours',
            (pickup_date::timestamp AT TIME ZONE 'Asia/Shanghai') + INTERVAL '24 hours'
        )
        WHERE status = 'reserved' AND expires_at IS NULL
        """
    )

    # 2. Prevent physical deletion of product_specs referenced by orders or pickup reservations.
    _replace_spec_fk("order_items", "spec_id", "RESTRICT", "fk_order_items_spec_id_restrict")
    _replace_spec_fk(
        "pickup_reservations",
        "product_spec_id",
        "RESTRICT",
        "fk_pickup_reservations_spec_id_restrict",
    )


def downgrade() -> None:
    _replace_spec_fk(
        "pickup_reservations",
        "product_spec_id",
        "SET NULL",
        "pickup_reservations_product_spec_id_fkey",
    )
    _replace_spec_fk(
        "order_items",
        "spec_id",
        "SET NULL",
        "fk_order_items_spec",
    )
