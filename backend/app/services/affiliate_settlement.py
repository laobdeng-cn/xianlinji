"""Commission maturity, reservations and manual payout accounting."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session

from app.models.affiliate import AffiliateAttribution, AffiliateLedgerEntry, AffiliateLink, AffiliateProfile
from app.models.after_sales import AfterSaleItem, AfterSaleRequest
from app.models.order import MerchantOrder, OrderItem
from app.models.withdrawal import CommissionWithdrawal, WithdrawalEvent
from app.services.affiliate import utc_now, yuan
from app.services.after_sales import item_case, open_case

SETTLEMENT_DAYS = 7
RESERVED = ("requested", "approved", "processing", "payout_pending")


@dataclass(frozen=True)
class Balance:
    pending: int
    mature: int
    after_sale_hold: int
    reserved: int
    paid: int

    @property
    def free(self) -> int:
        return self.mature - self.after_sale_hold - self.reserved - self.paid

    def snapshot(self) -> dict:
        return {
            "pending_amount": yuan(self.pending), "held_amount": yuan(self.after_sale_hold),
            "available_amount": yuan(max(0, self.free)), "reserved_amount": yuan(self.reserved),
            "paid_amount": yuan(self.paid), "shortfall_amount": yuan(max(0, self.paid - self.mature)),
            "settlement_days": SETTLEMENT_DAYS,
        }


def balance(db: Session, promoter_id: UUID, now: datetime | None = None) -> Balance:
    cutoff = (now or utc_now()) - timedelta(days=SETTLEMENT_DAYS)
    mature = (MerchantOrder.status == "completed") & MerchantOrder.completed_at.is_not(None) & (MerchantOrder.completed_at <= cutoff)
    affects_item = select(AfterSaleItem.request_id).where(
        AfterSaleItem.request_id == AfterSaleRequest.id, AfterSaleItem.order_item_id == OrderItem.id,
    ).correlate(AfterSaleRequest, OrderItem).exists()
    held = select(AfterSaleRequest.id).where(
        AfterSaleRequest.merchant_order_id == MerchantOrder.id,
        open_case(), or_(~item_case(AfterSaleRequest.id), affects_item),
    ).correlate(MerchantOrder, OrderItem).exists()
    earned = AffiliateLedgerEntry.amount_cents
    ledger = (select(
        func.sum(earned).filter(~mature),
        func.sum(earned).filter(mature),
        func.sum(earned).filter(mature, held),
    ).select_from(AffiliateLink)
      .join(AffiliateAttribution, AffiliateAttribution.link_id == AffiliateLink.id)
      .join(AffiliateLedgerEntry, AffiliateLedgerEntry.order_item_id == AffiliateAttribution.order_item_id)
      .join(OrderItem, OrderItem.id == AffiliateAttribution.order_item_id)
      .join(MerchantOrder, MerchantOrder.id == OrderItem.merchant_order_id)
      .where(AffiliateLink.promoter_id == promoter_id)).subquery()
    payouts = (select(
        func.sum(CommissionWithdrawal.amount_cents).filter(CommissionWithdrawal.status.in_(RESERVED)),
        func.sum(CommissionWithdrawal.amount_cents).filter(CommissionWithdrawal.status == "paid"),
    ).where(CommissionWithdrawal.promoter_id == promoter_id)).subquery()
    # A single PostgreSQL statement keeps balances consistent even during a concurrent callback.
    values = db.execute(select(*ledger.c, *payouts.c).select_from(ledger.join(payouts, true()))).one()
    return Balance(*(int(value or 0) for value in values))


def lock_profile(db: Session, user_id: UUID) -> AffiliateProfile:
    row = db.scalar(select(AffiliateProfile).where(AffiliateProfile.user_id == user_id).with_for_update())
    if row is None:
        raise HTTPException(404, "推广账户不存在")
    return row


def lock_child_promoters(db: Session, child_id: UUID) -> None:
    users = select(AffiliateLink.promoter_id).join(
        AffiliateAttribution, AffiliateAttribution.link_id == AffiliateLink.id,
    ).join(OrderItem, OrderItem.id == AffiliateAttribution.order_item_id).where(
        OrderItem.merchant_order_id == child_id, AffiliateAttribution.commission_cents > 0,
    )
    db.scalars(select(AffiliateProfile.user_id).where(AffiliateProfile.user_id.in_(users))
               .order_by(AffiliateProfile.user_id).with_for_update()).all()


def record_event(db: Session, row: CommissionWithdrawal, actor: UUID | None, action: str, note: str | None = None, *,
                 operation_id: UUID | None = None, payout_attempt_id: UUID | None = None) -> None:
    db.add(WithdrawalEvent(withdrawal_id=row.id, actor_user_id=actor, revision=row.revision, action=action, note=note,
                           operation_id=operation_id, payout_attempt_id=payout_attempt_id))
