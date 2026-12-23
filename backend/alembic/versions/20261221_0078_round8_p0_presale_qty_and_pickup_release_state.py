"""Round 8 P0: persist presale_reserved_qty, add pickup stock_release_status, fix legacy future pickup expires_at, RESTRICT redemption_cards spec FK.

Revision ID: 20261221_0078
Revises: 20261221_0077
Create Date: 2026-12-21 21:35:00
"""

from alembic import op
import sqlalchemy as sa

revision = "20261221_0078"
down_revision = "20261221_0077"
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
    # 1. Track exact presale quota actually reserved by each order item & pickup reservation.
    #    Legacy rows default to 0 so cancelling/expiring historical records never falsely frees new presale quota.
    op.add_column(
        "order_items",
        sa.Column("presale_reserved_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint(
        "ck_order_item_presale_reserved_qty",
        "order_items",
        "presale_reserved_qty >= 0",
    )

    op.add_column(
        "pickup_reservations",
        sa.Column("presale_reserved_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint(
        "ck_pickup_reservations_presale_qty",
        "pickup_reservations",
        "presale_reserved_qty >= 0",
    )

    # 2. Separate expiration status from stock-release audit state so ambiguous legacy multi-spec rows
    #    never block the expiry queue while remaining visible for platform manual inventory review.
    op.add_column(
        "pickup_reservations",
        sa.Column(
            "stock_release_status",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'not_needed'"),
        ),
    )
    op.create_check_constraint(
        "ck_pickup_reservations_release_status",
        "pickup_reservations",
        "stock_release_status IN ('not_needed','released','manual_review')",
    )
    op.create_index(
        "ix_pickup_reservations_release_status",
        "pickup_reservations",
        ["stock_release_status", "created_at"],
    )

    # 3. Extend expires_at for legacy reserved future-dated reservations created before the 48h pickup-date cap
    #    whose expires_at was set earlier than the end of their promised pickup_date (Asia/Shanghai).
    op.execute(
        """
        UPDATE pickup_reservations
        SET expires_at = (pickup_date::timestamp AT TIME ZONE 'Asia/Shanghai') + INTERVAL '24 hours'
        WHERE status = 'reserved'
          AND expires_at IS NOT NULL
          AND expires_at < (pickup_date::timestamp AT TIME ZONE 'Asia/Shanghai') + INTERVAL '24 hours'
        """
    )

    # 4. Protect product_specs referenced by corporate redemption cards with ON DELETE RESTRICT.
    _replace_spec_fk(
        "redemption_cards",
        "product_spec_id",
        "RESTRICT",
        "fk_redemption_cards_spec_id_restrict",
    )


def downgrade() -> None:
    bind = op.get_bind()
    in_flight_order_presale = bind.execute(
        sa.text(
            """
            SELECT COUNT(*)
            FROM order_items oi
            JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
            JOIN consumer_orders co ON co.id = mo.consumer_order_id
            WHERE oi.presale_reserved_qty > 0
              AND co.status = 'pending_payment'
            """
        )
    ).scalar() or 0
    in_flight_pickup_presale = bind.execute(
        sa.text(
            """
            SELECT COUNT(*)
            FROM pickup_reservations
            WHERE presale_reserved_qty > 0
              AND status = 'reserved'
            """
        )
    ).scalar() or 0
    unresolved_manual_review = bind.execute(
        sa.text(
            """
            SELECT COUNT(*)
            FROM pickup_reservations
            WHERE stock_release_status = 'manual_review'
            """
        )
    ).scalar() or 0
    if in_flight_order_presale or in_flight_pickup_presale or unresolved_manual_review:
        raise RuntimeError(
            "Refusing destructive downgrade of 20261221_0078: active presale reservations or "
            "unresolved manual stock-review records exist "
            f"(pending_order_presale={in_flight_order_presale}, "
            f"active_pickup_presale={in_flight_pickup_presale}, "
            f"manual_review={unresolved_manual_review}). "
            "Resolve or settle them before rolling back."
        )
    _replace_spec_fk(
        "redemption_cards",
        "product_spec_id",
        "SET NULL",
        "redemption_cards_product_spec_id_fkey",
    )
    op.drop_index("ix_pickup_reservations_release_status", table_name="pickup_reservations")
    op.drop_constraint("ck_pickup_reservations_release_status", "pickup_reservations", type_="check")
    op.drop_column("pickup_reservations", "stock_release_status")
    op.drop_constraint("ck_pickup_reservations_presale_qty", "pickup_reservations", type_="check")
    op.drop_column("pickup_reservations", "presale_reserved_qty")
    op.drop_constraint("ck_order_item_presale_reserved_qty", "order_items", type_="check")
    op.drop_column("order_items", "presale_reserved_qty")
