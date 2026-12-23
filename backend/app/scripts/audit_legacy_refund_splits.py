"""Read-only audit script for P0-04 legacy mixed-payment refund principal/bonus & parent-order reconciliation.

Usage (read-only, zero DB writes):
    python -m app.scripts.audit_legacy_refund_splits
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
import json
import sys

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.after_sales import AfterSaleRequest
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.phase5_p1 import ConsumerWalletLedger
from app.models.refund import RefundRecord
from app.services.after_sales import (
    record_total_refund_cents,
    record_wallet_refund_cents,
    record_wechat_refund_cents,
)
from app.services.wallet_checkout import cash_payable_cents


def collect_legacy_refund_audit() -> dict:
    """Inspect every succeeded refund record AND parent-order cumulative totals against channel caps & wallet ledger."""
    record_discrepancies: list[dict] = []
    order_discrepancies: list[dict] = []
    checked = 0

    order_totals: dict[str, dict] = {}
    ledger_cache: dict[tuple, int] = {}

    with SessionLocal() as db:
        rows = db.execute(
            select(RefundRecord, ConsumerOrder, AfterSaleRequest, MerchantOrder)
            .join(ConsumerOrder, ConsumerOrder.id == RefundRecord.consumer_order_id)
            .join(AfterSaleRequest, AfterSaleRequest.id == RefundRecord.after_sale_request_id)
            .join(MerchantOrder, MerchantOrder.id == AfterSaleRequest.merchant_order_id)
            .where(RefundRecord.state == "succeeded")
            .order_by(RefundRecord.created_at.asc(), RefundRecord.id.asc())
        ).all()

        for rec, parent, case, child in rows:
            checked += 1
            rec_wx = record_wechat_refund_cents(rec)
            rec_wal = record_wallet_refund_cents(rec)
            rec_total = record_total_refund_cents(rec)
            principal = int(rec.wallet_principal_refund_cents or 0)
            bonus = int(rec.wallet_bonus_refund_cents or 0)
            claim_cents = int(case.requested_amount * 100)
            parent_total_cents = int((parent.total_amount * Decimal("100")).quantize(Decimal("1")))
            parent_wallet = int(parent.wallet_applied_cents or 0)
            parent_principal = int(parent.wallet_principal_cents or 0)
            parent_bonus = int(parent.wallet_bonus_cents or 0)
            parent_cash = cash_payable_cents(parent)

            cache_key = (parent.user_id, str(parent.id))
            if cache_key not in ledger_cache:
                ledger_rows = db.scalars(
                    select(ConsumerWalletLedger).where(
                        ConsumerWalletLedger.user_id == parent.user_id,
                        ConsumerWalletLedger.reference_id == str(parent.id),
                        ConsumerWalletLedger.kind == "refund",
                    )
                ).all()
                ledger_cache[cache_key] = sum(int(r.delta_cents or 0) for r in ledger_rows)
            ledger_wallet_total = ledger_cache[cache_key]

            pid_str = str(parent.id)
            agg = order_totals.get(pid_str)
            if agg is None:
                agg = {
                    "consumer_order_id": pid_str,
                    "refund_record_ids": [],
                    "order_total_cents": parent_total_cents,
                    "order_cash_payable_cents": parent_cash,
                    "order_wallet_applied_cents": parent_wallet,
                    "order_wallet_principal_cents": parent_principal,
                    "order_wallet_bonus_cents": parent_bonus,
                    "order_wallet_refund_ledger_cents": ledger_wallet_total,
                    "sum_total_refund_cents": 0,
                    "sum_wechat_refund_cents": 0,
                    "sum_wallet_refund_cents": 0,
                    "sum_wallet_principal_refund_cents": 0,
                    "sum_wallet_bonus_refund_cents": 0,
                }
                order_totals[pid_str] = agg

            agg["refund_record_ids"].append(str(rec.id))
            agg["sum_total_refund_cents"] += rec_total
            agg["sum_wechat_refund_cents"] += rec_wx
            agg["sum_wallet_refund_cents"] += rec_wal
            agg["sum_wallet_principal_refund_cents"] += principal
            agg["sum_wallet_bonus_refund_cents"] += bonus

            issues: list[str] = []
            if rec_wal > 0 and (principal + bonus) != rec_wal:
                issues.append(f"wallet_split_mismatch(wallet={rec_wal},principal={principal},bonus={bonus})")
            if rec_total != claim_cents:
                issues.append(f"total_vs_claim_mismatch(total={rec_total},claim={claim_cents})")
            if rec_wx > parent_cash:
                issues.append(f"wechat_exceeds_cash(wx={rec_wx},cash={parent_cash})")
            if rec_wal > parent_wallet:
                issues.append(f"wallet_exceeds_applied(wal={rec_wal},applied={parent_wallet})")
            if parent_wallet > 0 and rec_wal > 0 and ledger_wallet_total <= 0:
                issues.append("missing_wallet_refund_ledger")

            if issues:
                record_discrepancies.append(
                    {
                        "refund_record_id": str(rec.id),
                        "consumer_order_id": pid_str,
                        "merchant_order_id": str(child.id),
                        "refund_channel": (
                            "mixed" if (rec_wx > 0 and rec_wal > 0) else ("wallet" if rec_wal > 0 else "wechat")
                        ),
                        "claim_cents": claim_cents,
                        "wechat_refund_cents": rec_wx,
                        "wallet_refund_cents": rec_wal,
                        "wallet_principal_refund_cents": principal,
                        "wallet_bonus_refund_cents": bonus,
                        "order_cash_payable_cents": parent_cash,
                        "order_wallet_applied_cents": parent_wallet,
                        "order_wallet_refund_ledger_cents": ledger_wallet_total,
                        "issues": issues,
                    }
                )

    # Parent-order cumulative channel caps & exact wallet ledger equality check
    for agg in order_totals.values():
        o_issues: list[str] = []
        if agg["sum_total_refund_cents"] > agg["order_total_cents"]:
            o_issues.append(
                f"order_total_over_refunded(sum={agg['sum_total_refund_cents']},paid={agg['order_total_cents']})"
            )
        if agg["sum_wechat_refund_cents"] > agg["order_cash_payable_cents"]:
            o_issues.append(
                f"order_wechat_over_refunded(sum={agg['sum_wechat_refund_cents']},cash={agg['order_cash_payable_cents']})"
            )
        if agg["sum_wallet_refund_cents"] > agg["order_wallet_applied_cents"]:
            o_issues.append(
                f"order_wallet_over_refunded(sum={agg['sum_wallet_refund_cents']},applied={agg['order_wallet_applied_cents']})"
            )
        if (
            (agg["order_wallet_principal_cents"] + agg["order_wallet_bonus_cents"]) == agg["order_wallet_applied_cents"]
            and agg["order_wallet_applied_cents"] > 0
        ):
            if agg["sum_wallet_principal_refund_cents"] > agg["order_wallet_principal_cents"]:
                o_issues.append(
                    f"order_wallet_principal_over_refunded(sum={agg['sum_wallet_principal_refund_cents']},"
                    f"paid={agg['order_wallet_principal_cents']})"
                )
            if agg["sum_wallet_bonus_refund_cents"] > agg["order_wallet_bonus_cents"]:
                o_issues.append(
                    f"order_wallet_bonus_over_refunded(sum={agg['sum_wallet_bonus_refund_cents']},"
                    f"paid={agg['order_wallet_bonus_cents']})"
                )
        if agg["sum_wallet_refund_cents"] != agg["order_wallet_refund_ledger_cents"]:
            o_issues.append(
                f"order_wallet_ledger_mismatch(sum_wallet_refund={agg['sum_wallet_refund_cents']},"
                f"ledger_total={agg['order_wallet_refund_ledger_cents']})"
            )
        if o_issues:
            order_discrepancies.append({**agg, "issues": o_issues})

    return {
        "checked_succeeded_refunds": checked,
        "checked_orders": len(order_totals),
        "discrepancy_count": len(record_discrepancies),
        "order_discrepancy_count": len(order_discrepancies),
        "discrepancies": record_discrepancies,
        "order_discrepancies": order_discrepancies,
    }


def main() -> int:
    report = collect_legacy_refund_audit()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if (report["discrepancy_count"] == 0 and report["order_discrepancy_count"] == 0) else 2


if __name__ == "__main__":
    sys.exit(main())
