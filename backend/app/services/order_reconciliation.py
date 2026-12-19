"""Read-only cash reconciliation for one authorized shop order, in fen."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.refund import RefundRecord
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
    for case, record in refunds:
        if record is None:
            if case.status == "approved_pending_refund":
                pending += 1
            continue
        expected_tx = parent.wx_transaction_id or (wallet_transaction_ref(parent.id) if parent.wallet_applied_cents else None)
        if record.consumer_order_id != parent.id or record.original_transaction_id not in {parent.wx_transaction_id, expected_tx}:
            review = True
            continue
        allowed_totals = {parent.total_amount * 100, cash_payable_cents(parent)}
        claim_cents = int(case.requested_amount * 100)
        refund_amount_ok = (
            record.refund_cents == claim_cents
            or (0 < record.refund_cents < claim_cents and parent.wallet_applied_cents >= (claim_cents - record.refund_cents))
        )
        if (record.exception_code or record.total_cents not in allowed_totals
                or not refund_amount_ok
                or record.state in ("abnormal", "verification_required")
                or (record.state == "succeeded") != (record.verified_at is not None)):
            review = True
        if record.state == "closed":
            continue
        reserved += record.refund_cents
        if record.state == "succeeded" and record.verified_at is not None:
            refunded += record.refund_cents
        else:
            pending += 1
    return {
        "goods_cents": goods, "coupon_cents": child.coupon_discount, "points_cents": child.points_discount,
        "delivery_cents": delivery, "charged_cents": charged, "paid_cents": collected,
        "refunded_cents": refunded, "net_cents": collected - refunded,
        "pending_refunds": pending, "needs_review": review or reserved > collected,
    }
