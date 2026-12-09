"""Compare normalized channel statements against the payout ledger."""

from collections import Counter
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.withdrawal import CommissionPayoutAttempt as Attempt, CommissionWithdrawal
from app.services.affiliate import yuan
from app.services.commission_channel import StatementRow, mismatched_binding
from app.services.commission_payout import SANDBOX_ACCOUNT, SANDBOX_CHANNEL
from app.services.wechat_time import SHANGHAI


class StatementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date
    rows: list[StatementRow] = Field(max_length=1000)


def reconcile(db: Session, request: StatementIn, *, channel: str = SANDBOX_CHANNEL,
              account: str = SANDBOX_ACCOUNT, appid: str | None = None) -> dict:
    if request.day == date.max:
        raise HTTPException(422, "无效账单日期")
    start = datetime.combine(request.day, time.min, SHANGHAI)
    end = start + timedelta(days=1)
    supplied = Counter(item.attempt_id for item in request.rows)
    references = Counter(item.reference for item in request.rows if item.reference)
    settled_today = and_(Attempt.status == "succeeded", CommissionWithdrawal.status == "paid",
                         CommissionWithdrawal.paid_at >= start, CommissionWithdrawal.paid_at < end)
    records = db.execute(
        select(Attempt, settled_today.label("settled_today"), CommissionWithdrawal.status)
        .join(CommissionWithdrawal, CommissionWithdrawal.id == Attempt.withdrawal_id)
        .where(Attempt.channel == channel, Attempt.channel_account == account, Attempt.channel_appid == appid,
               or_(Attempt.id.in_(supplied.keys()), settled_today))
        .order_by(Attempt.id)
    ).all()
    local = {attempt.id: (attempt, expected, status) for attempt, expected, status in records}
    items = []
    for incoming in request.rows:
        attempt, expected, status = local.get(incoming.attempt_id, (None, False, None))
        if supplied[incoming.attempt_id] > 1 or (incoming.reference and references[incoming.reference] > 1):
            outcome = "duplicate"
        elif attempt is None:
            outcome = "missing_platform"
        else:
            outcome = mismatched_binding(attempt, incoming)
            if not outcome:
                if attempt.status != "succeeded" or status != "paid":
                    outcome = "not_settled"
                elif not attempt.channel_reference or incoming.reference != attempt.channel_reference:
                    outcome = "reference_mismatch"
                else:
                    outcome = "matched" if expected else "date_mismatch"
        items.append({"attempt_id": incoming.attempt_id, "channel_reference": incoming.reference,
                      "platform_amount": yuan(attempt.amount_cents) if attempt else None,
                      "channel_amount": yuan(incoming.amount_cents), "outcome": outcome})
    for attempt, expected, _ in records:
        if expected and attempt.id not in supplied:
            items.append({"attempt_id": attempt.id, "channel_reference": attempt.channel_reference,
                          "platform_amount": yuan(attempt.amount_cents), "channel_amount": None, "outcome": "missing_channel"})
    counts = Counter(item["outcome"] for item in items)
    return {"day": request.day, "items": items, "matched": counts["matched"], "attention": len(items) - counts["matched"]}
