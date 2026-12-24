"""Round 15: durable row-level presale_freeze_snapshots table and untagged regular-sales audit separation (R7-P1-01).

Revision ID: 20261224_0082
Revises: 20261223_0081
Create Date: 2026-12-24 08:15:00
"""

from __future__ import annotations

import re
from uuid import UUID

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261224_0082"
down_revision = "20261223_0081"
branch_labels = None
depends_on = None

_FROZEN_BLOCK_RE = re.compile(r"FROZEN\[([^\]]+)")


def upgrade() -> None:
    op.create_table(
        "presale_freeze_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("original_presale_reserved_qty", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default=sa.text("'frozen'")),
        sa.Column("reason", sa.String(255), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("entity_type IN ('order_item','pickup_reservation')", name="ck_presale_freeze_entity_type"),
        sa.CheckConstraint("original_presale_reserved_qty > 0", name="ck_presale_freeze_orig_qty"),
        sa.CheckConstraint("status IN ('frozen','restored','confirmed_zero')", name="ck_presale_freeze_status"),
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_presale_freeze_entity"),
    )
    op.create_index("ix_presale_freeze_snapshots_product", "presale_freeze_snapshots", ["product_id", "status"])

    op.add_column(
        "presale_reconciliation_audits",
        sa.Column("untagged_paid_order_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )

    bind = op.get_bind()

    # 1. Materialize any row-level freeze tokens recorded by 0081 into presale_freeze_snapshots.
    audit_rows = bind.execute(
        sa.text("SELECT id, product_id, note FROM presale_reconciliation_audits WHERE frozen_suspect_qty > 0")
    ).all()
    for _aid, prod_id, note in audit_rows:
        m = _FROZEN_BLOCK_RE.search(note or "")
        if not m:
            continue
        for token in m.group(1).split(","):
            parts = token.strip().split(":")
            if len(parts) != 3:
                continue
            prefix, raw_id, raw_qty = parts
            entity_type = "order_item" if prefix == "oi" else ("pickup_reservation" if prefix == "pr" else "")
            if not entity_type:
                continue
            try:
                ent_id = UUID(raw_id)
                qty = int(raw_qty)
            except ValueError:
                continue
            if qty <= 0:
                continue
            bind.execute(
                sa.text(
                    """
                    INSERT INTO presale_freeze_snapshots (
                        product_id, entity_type, entity_id, original_presale_reserved_qty, status, reason
                    )
                    VALUES (:pid, :etype, :eid, :qty, 'frozen', '0081冻结存疑预售占用原始快照')
                    ON CONFLICT (entity_type, entity_id) DO NOTHING
                    """
                ),
                {"pid": prod_id, "etype": entity_type, "eid": ent_id, "qty": qty},
            )

    # 2. Populate untagged_paid_order_qty on all presale_reconciliation_audits rows to separate
    #    historical regular-sales paid volume from presale-tagged volume.
    products = bind.execute(
        sa.text("SELECT id FROM products WHERE presale_sold_count > 0")
    ).all()
    for (prod_id,) in products:
        untagged_paid = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(oi.quantity), 0)
                    FROM order_items oi
                    JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                    JOIN consumer_orders co ON co.id = mo.consumer_order_id
                    WHERE oi.product_id = :pid
                      AND co.status = 'paid'
                      AND oi.presale_reserved_qty = 0
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )
        bind.execute(
            sa.text(
                """
                UPDATE presale_reconciliation_audits
                SET untagged_paid_order_qty = :upaid
                WHERE product_id = :pid
                """
            ),
            {"pid": prod_id, "upaid": untagged_paid},
        )


def downgrade() -> None:
    bind = op.get_bind()
    snap_count = bind.execute(
        sa.text("SELECT COUNT(*) FROM presale_freeze_snapshots")
    ).scalar() or 0
    if snap_count:
        raise RuntimeError(
            f"Refusing downgrade of 20261224_0082: {snap_count} row-level freeze snapshot records "
            "exist in presale_freeze_snapshots. Archive evidence before rolling back."
        )
    op.drop_column("presale_reconciliation_audits", "untagged_paid_order_qty")
    op.drop_index("ix_presale_freeze_snapshots_product", table_name="presale_freeze_snapshots")
    op.drop_table("presale_freeze_snapshots")
