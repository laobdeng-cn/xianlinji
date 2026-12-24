"""Round 14/15: forward-fix suspect presale_reserved_qty from old 0079 upgrades without freezing normal presale orders due to historical regular-sales paid rows.

Revision ID: 20261223_0081
Revises: 20261223_0080
Create Date: 2026-12-23 22:20:00
"""

from alembic import op
import sqlalchemy as sa

revision = "20261223_0081"
down_revision = "20261223_0080"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "presale_reconciliation_audits",
        sa.Column("untagged_pending_gift_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "presale_reconciliation_audits",
        sa.Column("frozen_suspect_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )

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
        unrec_order_qty = int(
            bind.execute(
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
            ).scalar()
            or 0
        )

        unrec_pickup_qty = int(
            bind.execute(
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
            ).scalar()
            or 0
        )

        recorded_active_order_rows = bind.execute(
            sa.text(
                """
                SELECT oi.id, oi.presale_reserved_qty
                FROM order_items oi
                JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                JOIN consumer_orders co ON co.id = mo.consumer_order_id
                WHERE oi.product_id = :pid
                  AND co.status = 'pending_payment'
                  AND oi.presale_reserved_qty > 0
                ORDER BY oi.id
                """
            ),
            {"pid": prod_id},
        ).all()
        recorded_active_order_qty = sum(int(r[1] or 0) for r in recorded_active_order_rows)

        recorded_active_pickup_rows = bind.execute(
            sa.text(
                """
                SELECT id, presale_reserved_qty
                FROM pickup_reservations
                WHERE product_id = :pid
                  AND status = 'reserved'
                  AND presale_reserved_qty > 0
                ORDER BY id
                """
            ),
            {"pid": prod_id},
        ).all()
        recorded_active_pickup_qty = sum(int(r[1] or 0) for r in recorded_active_pickup_rows)

        # R7-P1-01: Distinguish explicitly presale-tagged paid orders (oi.presale_reserved_qty > 0)
        # from historical regular-sales paid orders (oi.presale_reserved_qty = 0) so prior normal
        # sales NEVER trigger false freezing of live presale orders.
        recorded_paid_order_qty = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(oi.presale_reserved_qty), 0)
                    FROM order_items oi
                    JOIN merchant_orders mo ON mo.id = oi.merchant_order_id
                    JOIN consumer_orders co ON co.id = mo.consumer_order_id
                    WHERE oi.product_id = :pid
                      AND co.status = 'paid'
                      AND oi.presale_reserved_qty > 0
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )

        untagged_paid_order_qty = int(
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

        recorded_picked_up_qty = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(presale_reserved_qty), 0)
                    FROM pickup_reservations
                    WHERE product_id = :pid
                      AND status = 'picked_up'
                      AND presale_reserved_qty > 0
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )

        untagged_picked_up_qty = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(quantity), 0)
                    FROM pickup_reservations
                    WHERE product_id = :pid
                      AND status = 'picked_up'
                      AND presale_reserved_qty = 0
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )

        redeemed_card_qty = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(quantity), 0)
                    FROM redemption_cards
                    WHERE product_id = :pid
                      AND status = 'redeemed'
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )

        active_gift_qty = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COALESCE(SUM(quantity), 0)
                    FROM gift_orders
                    WHERE product_id = :pid
                      AND status IN ('pending_claim', 'claimed')
                    """
                ),
                {"pid": prod_id},
            ).scalar()
            or 0
        )

        untagged_pending_gift_qty = int(
            bind.execute(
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
            ).scalar()
            or 0
        )

        # Explicit presale-only committed total (excludes historical untagged regular-sales paid rows).
        explicit_presale_committed = (
            recorded_active_order_qty
            + recorded_active_pickup_qty
            + recorded_paid_order_qty
            + recorded_picked_up_qty
            + redeemed_card_qty
            + active_gift_qty
        )

        # Freeze ONLY when explicit presale-only sources genuinely exceed presale_sold_count
        # (proving old-0079 over-attribution onto pending orders/reservations overlapping cards/gifts/presale-paid rows).
        frozen_suspect_qty = 0
        frozen_tokens: list[str] = []
        if (recorded_active_order_qty + recorded_active_pickup_qty) > 0 and explicit_presale_committed > int(sold_count):
            frozen_suspect_qty = recorded_active_order_qty + recorded_active_pickup_qty
            for oi_id, orig_qty in recorded_active_order_rows:
                frozen_tokens.append(f"oi:{oi_id}:{int(orig_qty)}")
            for pr_id, orig_qty in recorded_active_pickup_rows:
                frozen_tokens.append(f"pr:{pr_id}:{int(orig_qty)}")
            if recorded_active_order_qty > 0:
                bind.execute(
                    sa.text(
                        """
                        UPDATE order_items oi
                        SET presale_reserved_qty = 0
                        FROM merchant_orders mo
                        JOIN consumer_orders co ON co.id = mo.consumer_order_id
                        WHERE oi.merchant_order_id = mo.id
                          AND oi.product_id = :pid
                          AND co.status = 'pending_payment'
                          AND oi.presale_reserved_qty > 0
                        """
                    ),
                    {"pid": prod_id},
                )
                unrec_order_qty += recorded_active_order_qty
            if recorded_active_pickup_qty > 0:
                bind.execute(
                    sa.text(
                        """
                        UPDATE pickup_reservations
                        SET presale_reserved_qty = 0
                        WHERE product_id = :pid
                          AND status = 'reserved'
                          AND presale_reserved_qty > 0
                        """
                    ),
                    {"pid": prod_id},
                )
                unrec_pickup_qty += recorded_active_pickup_qty
            explicit_presale_committed -= frozen_suspect_qty

        has_discrepancy = (
            frozen_suspect_qty > 0
            or unrec_order_qty > 0
            or unrec_pickup_qty > 0
            or untagged_pending_gift_qty > 0
            or untagged_paid_order_qty > 0
            or untagged_picked_up_qty > 0
            or explicit_presale_committed != int(sold_count)
        )

        existing_row = bind.execute(
            sa.text(
                """
                SELECT id, status
                FROM presale_reconciliation_audits
                WHERE product_id = :pid
                ORDER BY created_at DESC
                LIMIT 1
                """
            ),
            {"pid": prod_id},
        ).first()

        if not has_discrepancy:
            continue

        presale_flag = "开启" if is_presale else "已暂停/关闭"
        limit_desc = str(presale_limit) if presale_limit is not None else "无限量"
        snap_suffix = f" FROZEN[{','.join(frozen_tokens)}]" if frozen_tokens else ""
        note = (
            f"0081核查 预售:{presale_flag}(限量:{limit_desc}) 计数:{sold_count} "
            f"冻结存疑:{frozen_suspect_qty} 待付旧单:{unrec_order_qty} 预约:{unrec_pickup_qty} "
            f"提货卡:{redeemed_card_qty} 未标待领赠礼:{untagged_pending_gift_qty} "
            f"未标历史已付:{untagged_paid_order_qty + untagged_picked_up_qty} 预售已确认:{explicit_presale_committed}"
            f"{snap_suffix}"
        )[:255]

        if existing_row is not None:
            bind.execute(
                sa.text(
                    """
                    UPDATE presale_reconciliation_audits
                    SET presale_sold_count = :sold,
                        unrecorded_active_order_qty = :uo,
                        unrecorded_active_pickup_qty = :up,
                        paid_and_recorded_qty = :known,
                        redeemed_card_qty = :cards,
                        active_gift_qty = :gifts,
                        untagged_pending_gift_qty = :ugifts,
                        frozen_suspect_qty = :frozen,
                        status = 'pending_review',
                        note = :note
                    WHERE id = :aid
                    """
                ),
                {
                    "aid": existing_row[0],
                    "sold": int(sold_count),
                    "uo": unrec_order_qty,
                    "up": unrec_pickup_qty,
                    "known": explicit_presale_committed,
                    "cards": redeemed_card_qty,
                    "gifts": active_gift_qty,
                    "ugifts": untagged_pending_gift_qty,
                    "frozen": frozen_suspect_qty,
                    "note": note,
                },
            )
        else:
            bind.execute(
                sa.text(
                    """
                    INSERT INTO presale_reconciliation_audits (
                        product_id, presale_sold_count, unrecorded_active_order_qty,
                        unrecorded_active_pickup_qty, paid_and_recorded_qty,
                        redeemed_card_qty, active_gift_qty,
                        untagged_pending_gift_qty, frozen_suspect_qty,
                        status, note
                    )
                    VALUES (:pid, :sold, :uo, :up, :known, :cards, :gifts, :ugifts, :frozen, 'pending_review', :note)
                    """
                ),
                {
                    "pid": prod_id,
                    "sold": int(sold_count),
                    "uo": unrec_order_qty,
                    "up": unrec_pickup_qty,
                    "known": explicit_presale_committed,
                    "cards": redeemed_card_qty,
                    "gifts": active_gift_qty,
                    "ugifts": untagged_pending_gift_qty,
                    "frozen": frozen_suspect_qty,
                    "note": note,
                },
            )


def downgrade() -> None:
    bind = op.get_bind()
    blocked = bind.execute(
        sa.text(
            """
            SELECT COUNT(*) FROM presale_reconciliation_audits
            WHERE status = 'pending_review'
               OR frozen_suspect_qty > 0
               OR untagged_pending_gift_qty > 0
            """
        )
    ).scalar() or 0
    if blocked:
        raise RuntimeError(
            f"Refusing downgrade of 20261223_0081: {blocked} audit records with pending_review, "
            "frozen_suspect_qty > 0, or untagged_pending_gift_qty > 0 remain."
        )
    op.drop_column("presale_reconciliation_audits", "frozen_suspect_qty")
    op.drop_column("presale_reconciliation_audits", "untagged_pending_gift_qty")
