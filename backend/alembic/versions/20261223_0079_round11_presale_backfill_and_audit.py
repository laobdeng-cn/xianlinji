"""Round 11: deterministic backfill of legacy presale_reserved_qty and durable manual audit table for ambiguous presale products.

Revision ID: 20261223_0079
Revises: 20261221_0078
Create Date: 2026-12-23 16:30:00
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261223_0079"
down_revision = "20261221_0078"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Durable audit log for any legacy presale product whose presale_sold_count cannot be
    #    deterministically reconciled against unrecorded active orders/reservations.
    op.create_table(
        "presale_reconciliation_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("presale_sold_count", sa.Integer(), nullable=False),
        sa.Column("unrecorded_active_order_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("unrecorded_active_pickup_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("paid_and_recorded_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(24), nullable=False, server_default=sa.text("'pending_review'")),
        sa.Column("note", sa.String(255), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending_review','resolved')", name="ck_presale_recon_audit_status"),
    )
    op.create_index("ix_presale_recon_audits_status", "presale_reconciliation_audits", ["status", "created_at"])

    # 2. Reconcile each presale product with presale_sold_count > 0:
    #    - If paid/completed + already-recorded active + unrecorded active == presale_sold_count,
    #      backfill presale_reserved_qty deterministically on those active order_items & pickup_reservations.
    #    - Otherwise (ambiguous historical mix where earlier pre-presale rows exist alongside post-presale rows),
    #      do NOT guess; write an explicit pending_review audit row for manual operator verification.
    bind = op.get_bind()
    presale_products = bind.execute(
        sa.text(
            """
            SELECT id, presale_sold_count
            FROM products
            WHERE is_presale = true
              AND presale_limit IS NOT NULL
              AND presale_sold_count > 0
            """
        )
    ).all()

    for prod_id, sold_count in presale_products:
        unrec_order_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(oi.quantity), 0)
                FROM order_items oi
                JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                JOIN consumer_orders co ON co.id = mo.consumer_order_id
                WHERE oi.product_id = :pid
                  AND co.status = 'pending_payment'
                  AND oi.presale_reserved_qty = 0
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        unrec_pickup_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM pickup_reservations
                WHERE product_id = :pid
                  AND status = 'reserved'
                  AND presale_reserved_qty = 0
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        if unrec_order_qty == 0 and unrec_pickup_qty == 0:
            continue

        recorded_active_order_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(oi.presale_reserved_qty), 0)
                FROM order_items oi
                JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                JOIN consumer_orders co ON co.id = mo.consumer_order_id
                WHERE oi.product_id = :pid
                  AND co.status = 'pending_payment'
                  AND oi.presale_reserved_qty > 0
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        recorded_active_pickup_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(presale_reserved_qty), 0)
                FROM pickup_reservations
                WHERE product_id = :pid
                  AND status = 'reserved'
                  AND presale_reserved_qty > 0
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        paid_order_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(oi.quantity), 0)
                FROM order_items oi
                JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                JOIN consumer_orders co ON co.id = mo.consumer_order_id
                WHERE oi.product_id = :pid
                  AND co.status = 'paid'
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        picked_up_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM pickup_reservations
                WHERE product_id = :pid
                  AND status = 'picked_up'
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        known_committed = int(recorded_active_order_qty + recorded_active_pickup_qty + paid_order_qty + picked_up_qty)
        total_candidate = known_committed + int(unrec_order_qty + unrec_pickup_qty)

        if total_candidate == int(sold_count):
            # Exact 1:1 deterministic reconciliation: safely backfill presale_reserved_qty on active legacy rows.
            if unrec_order_qty > 0:
                bind.execute(
                    sa.text(
                        """
                        UPDATE order_items oi
                        SET presale_reserved_qty = oi.quantity
                        FROM merchant_orders mo
                        JOIN consumer_orders co ON co.id = mo.consumer_order_id
                        WHERE oi.merchant_order_id = mo.id
                          AND oi.product_id = :pid
                          AND co.status = 'pending_payment'
                          AND oi.presale_reserved_qty = 0
                        """
                    ),
                    {"pid": prod_id},
                )
            if unrec_pickup_qty > 0:
                bind.execute(
                    sa.text(
                        """
                        UPDATE pickup_reservations
                        SET presale_reserved_qty = quantity
                        WHERE product_id = :pid
                          AND status = 'reserved'
                          AND presale_reserved_qty = 0
                        """
                    ),
                    {"pid": prod_id},
                )
        else:
            # Ambiguous legacy mix: record in durable audit table without guessing.
            bind.execute(
                sa.text(
                    """
                    INSERT INTO presale_reconciliation_audits (
                        product_id, presale_sold_count, unrecorded_active_order_qty,
                        unrecorded_active_pickup_qty, paid_and_recorded_qty, status, note
                    )
                    VALUES (:pid, :sold, :uo, :up, :known, 'pending_review', :note)
                    """
                ),
                {
                    "pid": prod_id,
                    "sold": int(sold_count),
                    "uo": int(unrec_order_qty),
                    "up": int(unrec_pickup_qty),
                    "known": known_committed,
                    "note": (
                        f"存量预售计数({sold_count})与活跃未标记订单/预约({unrec_order_qty + unrec_pickup_qty})"
                        f"+已确认占用({known_committed})不完全相等，已保留原值待人工核对"
                    ),
                },
            )


def downgrade() -> None:
    bind = op.get_bind()
    pending_audits = bind.execute(
        sa.text("SELECT COUNT(*) FROM presale_reconciliation_audits WHERE status = 'pending_review'")
    ).scalar() or 0
    if pending_audits:
        raise RuntimeError(
            f"Refusing downgrade of 20261223_0079: {pending_audits} unresolved presale reconciliation "
            "audit records remain in presale_reconciliation_audits."
        )
    op.drop_index("ix_presale_recon_audits_status", table_name="presale_reconciliation_audits")
    op.drop_table("presale_reconciliation_audits")
