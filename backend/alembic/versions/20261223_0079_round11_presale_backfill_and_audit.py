"""Round 11/13: durable manual audit table for legacy presale reconciliation without guesswork backfill.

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
    # 1. Durable audit log for any legacy product whose presale_sold_count > 0 cannot be
    #    100% proven from explicitly recorded post-0078 presale reservations/orders/cards/gifts.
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

    # 2. Audit ALL products with presale_sold_count > 0 (including products where is_presale was
    #    later turned off or presale_limit was cleared).
    #    CRITICAL: NEVER auto-backfill presale_reserved_qty on untagged legacy rows based on
    #    total-equality comparison! Even when unrec_order_qty == presale_sold_count, a legacy
    #    pre-presale unpaid order can coincide with a redeemed pickup card or gift order;
    #    auto-backfilling would cause cancelling the old order to wrongly release the card's quota.
    #    Keep untagged legacy rows at presale_reserved_qty = 0 and emit a pending_review audit row
    #    whenever untagged active rows exist or explicit known consumption does not equal sold_count.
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

        pending_gift_qty = bind.execute(
            sa.text(
                """
                SELECT COALESCE(SUM(quantity), 0)
                FROM gift_orders
                WHERE product_id = :pid
                  AND status = 'pending_claim'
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

        # Clean post-0078 state: zero untagged active rows, zero revocable untagged pending gifts,
        # AND explicit committed sources match sold_count.
        if (
            unrec_order_qty == 0
            and unrec_pickup_qty == 0
            and pending_gift_qty == 0
            and known_committed == int(sold_count)
        ):
            continue

        presale_flag = "开启" if is_presale else "已暂停/关闭"
        limit_desc = str(presale_limit) if presale_limit is not None else "无限量"
        note = (
            f"预售状态:{presale_flag}(限量:{limit_desc}) 计数:{sold_count} "
            f"未标记待付单:{unrec_order_qty} 未标记预约:{unrec_pickup_qty} "
            f"已付单:{paid_order_qty} 已核销预约:{picked_up_qty} "
            f"已兑提货卡:{redeemed_card_qty} 赠礼:{active_gift_qty} "
            f"已标记在途:{recorded_active_order_qty + recorded_active_pickup_qty}，未自动回填待人工核清"
        )[:255]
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
                "note": note,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    total_audits = bind.execute(
        sa.text("SELECT COUNT(*) FROM presale_reconciliation_audits")
    ).scalar() or 0
    if total_audits:
        raise RuntimeError(
            f"Refusing downgrade of 20261223_0079: {total_audits} audit records (pending or resolved) "
            "exist in presale_reconciliation_audits. Archive audit evidence before rolling back."
        )
    op.drop_index("ix_presale_recon_audits_status", table_name="presale_reconciliation_audits")
    op.drop_table("presale_reconciliation_audits")
