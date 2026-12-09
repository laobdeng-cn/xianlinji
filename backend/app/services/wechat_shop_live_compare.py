"""Compare verified livestreams with the same source data as their individual reports."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, select

from app.models.live import LiveSession
from app.models.store import Store
from app.models.wechat_shop_trade import WechatShopLiveBinding as Binding
from app.services.wechat_shop_live_report import report_datasets, report_summaries
from app.services.wechat_time import SHANGHAI


@dataclass(frozen=True)
class CompareScope:
    store_id: UUID | None
    start_day: date | None
    end_day: date | None


def comparison_query(scope: CompareScope, merchant_id: UUID | None = None):
    started = func.coalesce(LiveSession.started_at, Binding.started_at)
    query = select(
        LiveSession.id.label("session_id"), LiveSession.title, LiveSession.status, LiveSession.store_id,
        Store.name.label("store_name"), started.label("started_at"),
    ).select_from(LiveSession).join(Binding, (Binding.session_id == LiveSession.id) & (Binding.store_id == LiveSession.store_id)).join(
        Store, Store.id == LiveSession.store_id,
    )
    if merchant_id is not None:
        query = query.where(Store.merchant_id == merchant_id)
    if scope.store_id is not None:
        query = query.where(Store.id == scope.store_id)
    if scope.start_day is not None:
        query = query.where(started >= datetime.combine(scope.start_day, time(), SHANGHAI))
    if scope.end_day is not None:
        query = query.where(started < datetime.combine(scope.end_day + timedelta(days=1), time(), SHANGHAI))
    return query.order_by(started.desc().nulls_last(), LiveSession.id)


def net_funds(summary: dict, kind: int, *, income: bool = False) -> int | None:
    records = [row for row in summary["funds"] if row["kind"] == kind]
    if not records:
        return None
    incoming = sum(row["cents"] for row in records if row["direction"] == 1)
    outgoing = sum(row["cents"] for row in records if row["direction"] == 2)
    return incoming - outgoing if income else outgoing - incoming


def comparison_row(session, summary: dict) -> dict:
    rate = None
    if summary["paid_cents"] > 0 and not (summary["unknown_paid"] or summary["unknown_refunds"]):
        rate = (Decimal(summary["refund_cents"]) / Decimal(summary["paid_cents"])).quantize(Decimal("0.0001"), ROUND_HALF_UP)
    return {
        **session, "summary": summary, "refund_rate": float(rate) if rate is not None else None,
        "receipt_cents": net_funds(summary, 1, income=True),
        "refund_out_cents": net_funds(summary, 3),
        "promoter_net_cents": net_funds(summary, 10),
        "platform_net_cents": net_funds(summary, 11),
        "supplier_net_cents": net_funds(summary, 12),
    }


def comparison_batch(db, sessions):
    ids = [row["session_id"] for row in sessions]
    datasets = report_datasets(ids)
    summaries = report_summaries(db, ids, *datasets)
    return [comparison_row(row, summaries[row["session_id"]]) for row in sessions], datasets


def comparison_page(db, scope: CompareScope, merchant_id: UUID | None, limit: int, offset: int) -> dict:
    query = comparison_query(scope, merchant_id)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    sessions = db.execute(query.limit(limit).offset(offset)).mappings().all()
    rows, _ = comparison_batch(db, sessions) if sessions else ([], None)
    return {"items": rows, "total": total}
