"""Validate and reconcile offline WeChat BASIC fund statements."""

import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.wechat_fund_bill import WechatFundBill
from app.models.wechat_trade_bill import WechatTradeBill
from app.services.wechat_trade_bills import MAX_BYTES, MAX_ROWS, clean, decode_csv, indexed, parse_amount, signed_amount

FUND_HEADER = {"记账时间", "微信支付业务单号", "资金流水单号", "业务名称", "业务类型", "收支类型", "收支金额", "账户结余"}
FUND_FOOTER = {"资金流水总笔数", "收入笔数", "收入金额", "支出笔数", "支出金额"}
FUND_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@|*-]{0,127}")
FUND_MONEY = re.compile(r"[0-9]{1,13}(?:\.[0-9]{1,2})?")
POSTINGS = {
    "交易": ("payment", "principal", "收入"),
    "扣除交易手续费": ("payment", "fee", "支出"),
    "退款": ("refund", "principal", "支出"),
    "退还交易手续费": ("refund", "fee", "收入"),
    "退款关闭": ("refund", "reversal", "收入"),
}
WINDOW_DAYS = 31


def normalized_header(value: str) -> str:
    return clean(value).replace("（元）", "(元)").removesuffix("(元)")


def balance_chain(rows: list[dict]) -> tuple[int, int]:
    for ordered in (rows, list(reversed(rows))):
        first = ordered[0]
        opening = first["balance_cents"] - first["delta_cents"]
        previous, timestamp = opening, first["booked_at"]
        for row in ordered:
            if row["booked_at"] < timestamp or row["balance_cents"] != previous + row["delta_cents"]:
                break
            previous, timestamp = row["balance_cents"], row["booked_at"]
        else:
            return opening, previous
    raise ValueError("账单账户结余无法逐笔衔接，请检查账户类型和完整的明细文件")


def parse_fund_bill(raw: bytes, bill_date: date) -> tuple[list[dict], dict]:
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("请选择不超过 8 MB 的资金账单")
    rows: list[dict] = []
    flow_ids = set()
    counts: Counter[str] = Counter()
    amounts: Counter[str] = Counter()
    try:
        reader = csv.reader(io.StringIO(decode_csv(raw), newline=""), strict=True)
        header = [normalized_header(cell) for cell in next(reader, [])]
        positions = indexed(header, FUND_HEADER, "请上传微信支付基本账户的资金明细 CSV")
        for cells in reader:
            if not any(cells):
                continue
            fields = [clean(cell) for cell in cells]
            if fields[0] == "资金流水总笔数":
                footer = indexed([normalized_header(cell) for cell in fields], FUND_FOOTER, "缺少资金账单汇总字段")
                totals = [clean(cell) for cell in next(reader, [])]
                integers = {"资金流水总笔数": len(rows), "收入笔数": counts["收入"], "支出笔数": counts["支出"]}
                if len(totals) != len(fields) or any(totals[footer[key]] != str(value) for key, value in integers.items()):
                    raise ValueError("资金账单汇总笔数与明细不一致")
                if any(parse_amount(totals[footer[kind + "金额"]], FUND_MONEY) != amounts[kind] for kind in ("收入", "支出")):
                    raise ValueError("资金账单收支合计与明细不一致")
                if any(any(extra) for extra in reader):
                    raise ValueError("资金账单汇总后仍有数据")
                if not rows:
                    raise ValueError("资金账单没有明细")
                opening, closing = balance_chain(rows)
                return rows, {"count": len(rows), "income_cents": amounts["收入"], "expense_cents": amounts["支出"],
                              "opening_cents": opening, "closing_cents": closing}
            if len(rows) >= MAX_ROWS or len(fields) != len(header):
                raise ValueError(f"第 {reader.line_num} 行列数无效或账单超过 {MAX_ROWS:,} 行")
            data = {name: fields[positions[name]] for name in FUND_HEADER}
            try:
                booked = datetime.strptime(data["记账时间"], "%Y-%m-%d %H:%M:%S")
                if booked.date() != bill_date:
                    raise ValueError("记账时间与所选账单日不一致")
                flow_id, business_id = data["资金流水单号"], data["微信支付业务单号"]
                if not FUND_ID.fullmatch(flow_id) or flow_id in flow_ids:
                    raise ValueError("资金流水单号无效或重复")
                if business_id and not FUND_ID.fullmatch(business_id):
                    raise ValueError("微信支付业务单号无效")
                direction, business_type, business_name = data["收支类型"], data["业务类型"], data["业务名称"]
                if direction not in ("收入", "支出") or not 1 <= len(business_type) <= 80 or len(business_name) > 80:
                    raise ValueError("收支类型或业务分类无效")
                value = parse_amount(data["收支金额"], FUND_MONEY)
                balance = signed_amount(data["账户结余"], FUND_MONEY)
            except ValueError as exc:
                raise ValueError(f"第 {reader.line_num} 行：{exc}") from exc
            flow_ids.add(flow_id)
            counts[direction] += 1
            amounts[direction] += value
            rows.append({"flow_id": flow_id, "business_id": business_id, "booked_at": booked.isoformat(sep=" "),
                         "business_type": business_type, "business_name": business_name, "direction": direction,
                         "cents": value, "delta_cents": value if direction == "收入" else -value, "balance_cents": balance})
    except csv.Error as exc:
        raise ValueError("资金账单的 CSV 格式无效") from exc
    raise ValueError("资金账单缺少汇总行")


def snapshots(db: Session, model, bill: WechatFundBill, start: date):
    versions = (select(model.id, func.row_number().over(
        partition_by=model.bill_date, order_by=(model.created_at.desc(), model.id.desc()),
    ).label("rank")).where(model.merchant_no == bill.merchant_no, model.appid == bill.appid,
                          model.bill_date.between(start, bill.bill_date)).subquery())
    return db.scalars(select(model).join(versions, versions.c.id == model.id)
                      .where(versions.c.rank == 1).order_by(model.bill_date)
                      .execution_options(yield_per=1))


def make_row(key, kind, business_id, trade, movements, *, outcome, issues, **amounts):
    return {
        "record_key": key, "source": "fund", "kind": kind, "line": None,
        "business_id": business_id, "trade_number": trade["trade_number"] if trade else None,
        "refund_number": trade["refund_number"] if trade else None,
        "trade_time": trade["trade_time"] if trade else None, "refund_state": trade["refund_state"] if trade else None,
        "movements": movements, "outcome": outcome, "issues": issues, "missing": amounts.get("missing", False),
        "expected_principal": amounts.get("expected_principal"), "posted_principal": amounts.get("posted_principal"),
        "expected_fee": amounts.get("expected_fee"), "posted_fee": amounts.get("posted_fee"),
        "fee_treatment": amounts.get("fee_treatment"),
    }


def compare_group(key, trades, movements, duplicates, end, fund_days):
    kind, business_id = key
    record_key = f"{kind}:{business_id}"
    trade = trades[0] if trades else None
    principal = fee = 0
    issues = []
    reversals = wrong_direction = False
    for movement in movements:
        _, component, expected = POSTINGS[movement["business_type"]]
        if component == "reversal":
            reversals = True
        elif movement["direction"] != expected:
            wrong_direction = True
        elif component == "principal":
            principal += movement["cents"]
        else:
            fee += movement["cents"]
    amounts = {"posted_principal": principal, "posted_fee": fee}
    if wrong_direction:
        issues.append("资金流水的收支方向与业务类型不符")
    if any(row["flow_id"] in duplicates for row in movements):
        issues.append("资金流水单号在多日账单重复")
    if len(trades) > 1:
        issues.append("同一微信业务单号匹配到多条交易明细")
    if issues:
        return make_row(record_key, kind, business_id, trade, movements, outcome="discrepancy", issues=issues, **amounts)
    if trade is None:
        issues.append("近 31 日已导入的交易账单中未匹配到本小程序单号")
        return make_row(record_key, kind, business_id, trade, movements, outcome="pending", issues=issues, **amounts)
    expected_principal, expected_fee = trade.get("settlement_cents"), trade.get("fee_cents")
    amounts.update(expected_principal=expected_principal, expected_fee=expected_fee)
    start = date.fromisoformat(trade["trade_time"][:10])
    if any(row["booked_at"][:10] < start.isoformat() for row in movements):
        issues.append("资金记账日早于对应付款或退款受理日")
        return make_row(record_key, kind, business_id, trade, movements, outcome="discrepancy", issues=issues, **amounts)
    if expected_principal is None or expected_fee is None:
        issues.append("交易账单缺少应结金额或手续费，请重新导入含费用字段的原始 ALL 账单")
        return make_row(record_key, kind, business_id, trade, movements, outcome="pending", issues=issues, **amounts)
    if reversals or trade["refund_state"] in ("FAIL", "CHANGE"):
        issues.append("涉及退款关闭或异常，请核查退款与资金流水")
        return make_row(record_key, kind, business_id, trade, movements, outcome="pending", issues=issues, **amounts)
    if (kind == "refund" and expected_fee > 0 and not fee and principal == expected_principal - expected_fee
            and any(row["business_type"] == "退款" for row in movements)
            and not any(row["business_type"] == "退还交易手续费" for row in movements)):
        amounts.update(fee_treatment="refund_net", posted_fee=None)
        issues.append("退款净额相符，按费用净扣模式核对，手续费未单列")
        return make_row(record_key, kind, business_id, trade, movements, outcome="matched", issues=issues, **amounts)
    if principal == expected_principal and fee == expected_fee:
        return make_row(record_key, kind, business_id, trade, movements, outcome="matched", issues=[], **amounts)

    has_principal = any(POSTINGS[row["business_type"]][1] == "principal" for row in movements)
    has_fee = any(POSTINGS[row["business_type"]][1] == "fee" for row in movements)
    no_principal = expected_principal > 0 and not has_principal
    no_fee = expected_fee > 0 and not has_fee
    if principal != expected_principal:
        issues.append("未找到应结款流水" if no_principal else "应结款与已记账金额不一致")
    if fee != expected_fee:
        issues.append("未找到手续费流水" if no_fee else "手续费与已记账金额不一致")
    if kind == "payment" and no_fee and principal == expected_principal - expected_fee and has_principal:
        issues.append("收款可能已按净额记账，请核对手续费凭证")
        return make_row(record_key, kind, business_id, trade, movements, outcome="pending", issues=issues, **amounts)
    covered = all(start + timedelta(days=offset) in fund_days for offset in range((end - start).days + 1))
    amounts["missing"] = no_principal or no_fee
    if not covered or (trade["refund_state"] == "PROCESSING" and not movements):
        issues.append("资金账单日期未连续覆盖，或退款在账单生成时仍待确认")
        return make_row(record_key, kind, business_id, trade, movements, outcome="pending", issues=issues,
                        **{**amounts, "missing": False})
    return make_row(record_key, kind, business_id, trade, movements, outcome="discrepancy", issues=issues, **amounts)


def reconcile_fund_bill(db: Session, bill: WechatFundBill, *, tracked: set[str]):
    start = date.fromordinal(max(1, bill.bill_date.toordinal() - WINDOW_DAYS + 1))
    days, movements, unknown, seen, duplicates = {}, defaultdict(list), [], set(), set()
    today = bill.bill_date.isoformat()
    daily_fees: Counter[str] = Counter()
    for current in snapshots(db, WechatFundBill, bill, start):
        if current.bill_date == bill.bill_date:
            current = bill
        days[current.bill_date] = current.totals
        for row in current.rows:
            flow = row["flow_id"]
            if flow in seen:
                duplicates.add(flow)
            seen.add(flow)
            category = POSTINGS.get(row["business_type"])
            if category and row["business_id"] and row["business_id"] != "0":
                movements[(category[0], row["business_id"])].append(row)
            elif current.bill_date == bill.bill_date:
                unknown.append(row)
            if current.bill_date == bill.bill_date and category and category[1] == "fee" and row["direction"] == category[2]:
                daily_fees[category[0]] += row["cents"]

    trades = defaultdict(list)
    trade_days = []
    for statement in snapshots(db, WechatTradeBill, bill, start):
        trade_days.append(statement.bill_date.isoformat())
        for row in statement.rows:
            if row["kind"] == "SUCCESS":
                trades[("payment", row["transaction_id"])].append(row)
            elif row["kind"] == "REFUND":
                trades[("refund", row["refund_id"])].append(row)
    results = []
    for key in sorted(trades.keys() | movements.keys()):
        postings, sources = movements.get(key, []), trades.get(key, [])
        active_today = any(row["booked_at"].startswith(today) for row in postings)
        current_source = any(row["trade_time"].startswith(today) for row in sources)
        if not (active_today or sources):
            continue
        row = compare_group(key, sources, postings, duplicates, bill.bill_date, days)
        if active_today or current_source or row["outcome"] != "matched" or row["record_key"] in tracked:
            results.append(row)

    for row in unknown:
        if row["flow_id"] in duplicates:
            outcome, issues = "discrepancy", ["资金流水单号在多日账单重复"]
        elif row["business_type"] in POSTINGS:
            outcome, issues = "pending", ["资金流水缺少可用于核查的微信业务单号"]
        else:
            outcome, issues = "other", []
        results.append(make_row(f"flow:{row['flow_id']}", "other", row["business_id"], None, [row],
                                outcome=outcome, issues=issues))
    yesterday = days.get(bill.bill_date - timedelta(days=1)) if bill.bill_date > date.min else None
    continuity = "unknown"
    if yesterday is not None:
        prior, opening = yesterday["closing_cents"], bill.totals["opening_cents"]
        continuity = "verified" if prior == opening else "discrepancy"
        if continuity == "discrepancy" or "balance:previous" in tracked:
            results.append(make_row("balance:previous", "balance", None, None, [],
                                    outcome="matched" if continuity == "verified" else "discrepancy",
                                    issues=[] if continuity == "verified" else ["上一日结余与当日期初余额不一致"],
                                    expected_principal=prior, posted_principal=opening))
    counts = Counter(row["outcome"] for row in results)
    totals = {
        **bill.totals, "fee_debits_cents": daily_fees["payment"], "fee_credits_cents": daily_fees["refund"],
        "matched": counts["matched"], "discrepancy": counts["discrepancy"], "pending": counts["pending"],
        "other": counts["other"], "missing": sum(row["missing"] for row in results),
        "continuity": continuity, "trade_days": trade_days, "from_date": start,
    }
    return totals, results


def fund_evidence(row: dict) -> str:
    facts = {name: value for name, value in row.items() if name != "line"}
    facts["movements"] = sorted(row["movements"], key=lambda item: (item["booked_at"], item["flow_id"]))
    return hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
