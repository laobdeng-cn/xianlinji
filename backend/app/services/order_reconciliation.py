"""Read-only cash reconciliation for one authorized shop order, in fen."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
from app.services.after_sales import (
    record_total_refund_cents,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
)
from app.services.wallet_checkout import cash_payable_cents, wallet_transaction_ref


def reconcile_shop_order(db: Session, parent: ConsumerOrder, child: MerchantOrder, lines: list[OrderItem]) -> dict:
    # No platform subsidy, commission, or merchant payout can be inferred from buyer payments.
    goods = sum(int(line.unit_price * 100) * line.quantity for line in lines)
    delivery = int(child.delivery_fee * 100) if child.delivery_fee else 0
    charged = int(child.charge_amount * 100)
    paid = parent.status == "paid" and parent.paid_at is not None
    collected = charged if paid else 0
    # Check the split against the payment without returning other shops' figures.
    basket, coupons, points = db.execute(select(
        func.sum(MerchantOrder.subtotal_amount + func.coalesce(MerchantOrder.delivery_fee, 0)),
        func.sum(MerchantOrder.coupon_discount), func.sum(MerchantOrder.points_discount),
    ).where(MerchantOrder.consumer_order_id == parent.id)).one()
    review = (
        (parent.status == "paid") != (parent.paid_at is not None)
        or (basket, coupons, points) != (parent.total_amount, parent.coupon_discount, parent.points_applied)
        or (paid and not parent.wx_transaction_id and not parent.wallet_applied_cents)
        or not lines
        or goods - child.coupon_discount - child.points_discount + delivery != charged
        or sum(line.coupon_discount for line in lines) != child.coupon_discount
        or sum(line.points_discount for line in lines) != child.points_discount
        or any((line.unit_price * line.quantity - line.line_total) * 100
               != line.coupon_discount + line.points_discount for line in lines)
    )
    # History displayed by the page is paginated. Include every refund here.
    refunds = db.execute(select(AfterSaleRequest, RefundRecord).outerjoin(
        RefundRecord, RefundRecord.after_sale_request_id == AfterSaleRequest.id,
    ).where(AfterSaleRequest.merchant_order_id == child.id))
    refunded = pending = reserved = 0
    pending_refund_cents = 0
    wechat_refunded_cents = wallet_refunded_cents = 0
    wechat_reserved_cents = wallet_reserved_cents = 0
    wallet_principal_refunded_cents = wallet_bonus_refunded_cents = 0
    wallet_split_needs_reconciliation = False
    valid_tx_ids: set[str] = set()
    if parent.wx_transaction_id:
        valid_tx_ids.add(parent.wx_transaction_id)
    if int(parent.wallet_applied_cents or 0) > 0:
        valid_tx_ids.add(wallet_transaction_ref(parent.id))
    for case, record in refunds:
        claim_cents = int(case.requested_amount * 100)
        if record is None:
            if case.status == "approved_pending_refund":
                pending += 1
                pending_refund_cents += claim_cents
            continue
        if record.consumer_order_id != parent.id or record.original_transaction_id not in valid_tx_ids:
            review = True
            continue
        allowed_totals = {int(parent.total_amount * 100), cash_payable_cents(parent)}
        rec_total = record_total_refund_cents(record)
        rec_wx = record_wechat_refund_cents(record)
        rec_wal = record_wallet_refund_cents(record)
        refund_amount_ok = (
            rec_total == claim_cents
            or record.refund_cents == claim_cents
            or (0 < record.refund_cents < claim_cents and int(parent.wallet_applied_cents or 0) >= (claim_cents - record.refund_cents))
        )
        if (record.exception_code or record.total_cents not in allowed_totals
                or not refund_amount_ok
                or record.state in ("abnormal", "verification_required")
                or (record.state == "succeeded") != (record.verified_at is not None)):
            review = True
        if record.state == "closed":
            continue
        # Legacy mixed rows created before channel breakdown columns still reflect full claim when wallet refunded
        effective_total = rec_total
        effective_wal = rec_wal
        if effective_total < claim_cents and int(parent.wallet_applied_cents or 0) > 0 and rec_wx == record.refund_cents:
            effective_wal = min(int(parent.wallet_applied_cents), claim_cents - rec_wx)
            effective_total = rec_wx + effective_wal
        reserved += effective_total
        wechat_reserved_cents += rec_wx
        wallet_reserved_cents += effective_wal
        if record.state == "succeeded" and record.verified_at is not None:
            refunded += effective_total
            wechat_refunded_cents += rec_wx
            wallet_refunded_cents += effective_wal
            rec_principal = int(record.wallet_principal_refund_cents or 0)
            rec_bonus = int(record.wallet_bonus_refund_cents or 0)
            if effective_wal > 0 and (rec_principal + rec_bonus) != effective_wal:
                wallet_split_needs_reconciliation = True
                review = True
            wallet_principal_refunded_cents += rec_principal
            wallet_bonus_refunded_cents += rec_bonus
        else:
            pending += 1
            pending_refund_cents += effective_total
    if (
        wechat_reserved_cents > cash_payable_cents(parent)
        or wallet_reserved_cents > int(parent.wallet_applied_cents or 0)
        or reserved > int(child.charge_amount * 100)
    ):
        review = True
    return {
        "goods_cents": goods, "coupon_cents": child.coupon_discount, "points_cents": child.points_discount,
        "delivery_cents": delivery, "charged_cents": charged, "paid_cents": collected,
        "refunded_cents": refunded,
        "wechat_refunded_cents": wechat_refunded_cents,
        "wallet_refunded_cents": wallet_refunded_cents,
        "wallet_principal_refunded_cents": wallet_principal_refunded_cents,
        "wallet_bonus_refunded_cents": wallet_bonus_refunded_cents,
        "wallet_split_needs_reconciliation": wallet_split_needs_reconciliation,
        "pending_refund_cents": pending_refund_cents,
        "net_cents": collected - refunded,
        "pending_refunds": pending, "needs_review": review or reserved > collected,
    }
