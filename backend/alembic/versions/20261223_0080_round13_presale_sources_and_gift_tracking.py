"""Round 13: explicit presale_reserved_qty tracking on gift_orders & redemption_cards plus audit source breakdown & safety recheck.

Revision ID: 20261223_0080
Revises: 20261223_0079
Create Date: 2026-12-23 17:40:00
"""

from alembic import op
import sqlalchemy as sa

revision = "20261223_0080"
down_revision = "20261223_0079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "gift_orders",
        sa.Column("presale_reserved_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "redemption_cards",
        sa.Column("presale_reserved_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "presale_reconciliation_audits",
        sa.Column("redeemed_card_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "presale_reconciliation_audits",
        sa.Column("active_gift_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )

    # Safety recheck for databases that upgraded through an earlier 0079 revision:
    # populate redeemed_card_qty & active_gift_qty on existing audit rows, and ensure any
    # product with presale_sold_count > 0 that still has unverified/mixed sources (including
    # paused presale or redeemed cards coexisting with active rows) has an explicit audit record.
    bind = op.get_bind()
    presale_products = bind.execute(
        sa.text(
            """
            SELECT id, presale_sold_count, is_presale, presale_limit
            FROM products
            WHERE presale_sold_count > 0
            """
        )
    ).all()

    for prod_id, sold_count, is_presale, presale_limit in presale_products:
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

        redeemed_card_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM redemption_cards
                WHERE product_id = :pid
                  AND status = 'redeemed'
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        active_gift_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM gift_orders
                WHERE product_id = :pid
                  AND status IN ('pending_claim', 'claimed')
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        untagged_pending_gift_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM gift_orders
                WHERE product_id = :pid
                  AND status = 'pending_claim'
                  AND presale_reserved_qty = 0
                """
            ),
            {"pid": prod_id},
        ).scalar() or 0

        known_committed = int(
            recorded_active_order_qty
            + recorded_active_pickup_qty
            + paid_order_qty
            + picked_up_qty
            + redeemed_card_qty
            + active_gift_qty
        )

        existing_audit_count = bind.execute(
            sa.text("SELECT COUNT(*) FROM presale_reconciliation_audits WHERE product_id = :pid"),
            {"pid": prod_id},
        ).scalar() or 0

        if existing_audit_count > 0:
            bind.execute(
                sa.text(
                    """
                    UPDATE presale_reconciliation_audits
                    SET redeemed_card_qty = :cards,
                        active_gift_qty = :gifts
                    WHERE product_id = :pid
                    """
                ),
                {"pid": prod_id, "cards": int(redeemed_card_qty), "gifts": int(active_gift_qty)},
            )
            continue

        needs_audit = (
            unrec_order_qty > 0
            or unrec_pickup_qty > 0
            or untagged_pending_gift_qty > 0
            or known_committed != int(sold_count)
        )
        if not needs_audit:
            continue

        presale_flag = "开启" if is_presale else "已暂停/关闭"
        limit_desc = str(presale_limit) if presale_limit is not None else "无限量"
        note = (
            f"0080复核 预售:{presale_flag}(限量:{limit_desc}) 计数:{sold_count} "
            f"未标记待付单:{unrec_order_qty} 未标记预约:{unrec_pickup_qty} "
            f"提货卡:{redeemed_card_qty} 赠礼:{active_gift_qty} 已确认:{known_committed}"
        )[:255]
        bind.execute(
            sa.text(
                """
                INSERT INTO presale_reconciliation_audits (
                    product_id, presale_sold_count, unrecorded_active_order_qty,
                    unrecorded_active_pickup_qty, paid_and_recorded_qty,
                    redeemed_card_qty, active_gift_qty, status, note
                )
                VALUES (:pid, :sold, :uo, :up, :known, :cards, :gifts, 'pending_review', :note)
                """
            ),
            {
                "pid": prod_id,
                "sold": int(sold_count),
                "uo": int(unrec_order_qty),
                "up": int(unrec_pickup_qty),
                "known": known_committed,
                "cards": int(redeemed_card_qty),
                "gifts": int(active_gift_qty),
                "note": note,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    tracked_gifts = bind.execute(
        sa.text("SELECT COUNT(*) FROM gift_orders WHERE presale_reserved_qty > 0")
    ).scalar() or 0
    tracked_cards = bind.execute(
        sa.text("SELECT COUNT(*) FROM redemption_cards WHERE presale_reserved_qty > 0")
    ).scalar() or 0
    audit_source_rows = bind.execute(
        sa.text(
            """
            SELECT COUNT(*) FROM presale_reconciliation_audits
            WHERE status = 'pending_review' OR redeemed_card_qty > 0 OR active_gift_qty > 0
            """
        )
    ).scalar() or 0
    if tracked_gifts or tracked_cards or audit_source_rows:
        raise RuntimeError(
            f"Refusing downgrade of 20261223_0080: tracked_gifts={tracked_gifts}, "
            f"tracked_cards={tracked_cards}, audit_source_rows={audit_source_rows}."
        )
    op.drop_column("presale_reconciliation_audits", "active_gift_qty")
    op.drop_column("presale_reconciliation_audits", "redeemed_card_qty")
    op.drop_column("redemption_cards", "presale_reserved_qty")
    op.drop_column("gift_orders", "presale_reserved_qty")
