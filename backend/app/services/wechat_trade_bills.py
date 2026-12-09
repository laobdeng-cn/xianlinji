"""Parse WeChat Pay ALL CSVs and compare their in-scope rows without writing orders."""

import csv
import io
import re
from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import NotRequired, TypedDict
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, load_only

from app.models.order import ConsumerOrder
from app.models.refund import RefundRecord
from app.models.wechat_trade_bill import WechatTradeBill
from app.services.wechat_time import SHANGHAI

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10_000

HEADER = {
    "交易时间", "公众账号ID", "商户号", "微信订单号", "商户订单号", "交易类型", "交易状态",
    "货币种类", "微信退款单号", "商户退款单号", "退款状态", "订单金额", "申请退款金额",
}
SUMMARY = {"总交易单数", "订单总金额", "申请退款总金额"}
ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
MERCHANT_NO = re.compile(r"[0-9]{8,10}")
MONEY = re.compile(r"[0-9]{1,10}(?:\.[0-9]{1,2})?")
TOTAL_MONEY = re.compile(r"[0-9]{1,14}(?:\.[0-9]{1,2})?")
REFUND_STATES = {"SUCCESS", "PROCESSING", "FAIL", "CHANGE"}
FINANCIAL_TOTALS = {"应结订单金额": "应结订单总金额", "退款金额": "退款总金额", "手续费": "手续费总金额"}


class BillRow(TypedDict):
    line: int
    trade_time: str
    kind: str
    trade_number: str
    transaction_id: str
    refund_number: str | None
    refund_id: str | None
    refund_state: str | None
    cents: int
    settlement_cents: NotRequired[int]
    fee_cents: NotRequired[int]


ORDER_FIELDS = load_only(
    ConsumerOrder.id, ConsumerOrder.status, ConsumerOrder.total_amount, ConsumerOrder.paid_at,
    ConsumerOrder.wx_paid_at, ConsumerOrder.wx_pay_appid, ConsumerOrder.wx_pay_mchid, ConsumerOrder.wx_transaction_id,
)


def parse_amount(value: str, pattern: re.Pattern = MONEY) -> int:
    if not pattern.fullmatch(value):
        raise ValueError("金额须为人民币元，最多两位小数")
    return int(Decimal(value) * 100)


def display_amount(cents: int) -> str:
    whole, fraction = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole}.{fraction:02d}"


def signed_amount(value: str, pattern: re.Pattern = MONEY) -> int:
    cents = parse_amount(value.removeprefix("-"), pattern)
    return -cents if value.startswith("-") else cents


def clean(field: str) -> str:
    return field.strip().removeprefix("`")


def indexed(headers: list[str], required: set[str], error: str) -> dict[str, int]:
    if len(headers) != len(set(headers)) or not required.issubset(headers):
        raise ValueError(error)
    return {name: index for index, name in enumerate(headers)}


def decode_csv(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ValueError("账单必须为 UTF-8 或 GB18030 编码的 CSV 文件") from exc


def parse_bill(raw: bytes, bill_date: date, merchant_no: str, appid: str) -> tuple[list[BillRow], int]:
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("请选择不超过 8 MB 的交易账单")
    rows: list[BillRow] = []
    keys: set[tuple[str, str]] = set()
    count = payment_total = refund_total = 0
    footer = False
    try:
        reader = csv.reader(io.StringIO(decode_csv(raw), newline=""), strict=True)
        headers = [clean(value) for value in next(reader, [])]
        index = indexed(headers, HEADER, "表头无法识别，请使用微信支付 ALL 类型交易账单 CSV")
        financial_totals = dict.fromkeys(FINANCIAL_TOTALS, 0) if FINANCIAL_TOTALS.keys() <= index.keys() else {}
        if {"退款申请时间", "退款成功时间"} & index.keys():
            raise ValueError("检测到退款专用账单，请导入含支付和退款的 ALL 类型交易账单")
        child_column = index.get("特约商户号")
        for cells in reader:
            if not any(cells):
                continue
            fields = [clean(value) for value in cells]
            if fields[0] == "总交易单数":
                footer = True
                summary = indexed(fields, SUMMARY, "账单汇总缺少必要字段")
                totals = [clean(value) for value in next(reader, [])]
                if len(totals) != len(fields) or not re.fullmatch(r"[0-9]{1,5}", totals[summary["总交易单数"]]):
                    raise ValueError("账单汇总无法识别")
                if (
                    int(totals[summary["总交易单数"]]) != count
                    or parse_amount(totals[summary["订单总金额"]], TOTAL_MONEY) != payment_total
                    or parse_amount(totals[summary["申请退款总金额"]], TOTAL_MONEY) != refund_total
                ):
                    raise ValueError("账单明细与汇总的笔数或金额不一致")
                for field, expected in financial_totals.items():
                    label = FINANCIAL_TOTALS[field]
                    if label not in summary or signed_amount(totals[summary[label]], TOTAL_MONEY) != expected:
                        raise ValueError(f"账单的{label}与明细不一致")
                if any(any(extra) for extra in reader):
                    raise ValueError("账单汇总后仍有数据")
                break

            count += 1
            if count > MAX_ROWS:
                raise ValueError("最多核对 10,000 行明细")
            line = reader.line_num
            if len(fields) != len(headers):
                raise ValueError(f"第 {line} 行列数与表头不一致")
            value = {name: fields[position] for name, position in index.items() if name in HEADER}

            try:
                trade_time = datetime.strptime(value["交易时间"], "%Y-%m-%d %H:%M:%S")
                if trade_time.date() != bill_date:
                    raise ValueError("交易时间与所选账单日不一致")
                if value["商户号"] != merchant_no:
                    raise ValueError("商户号与当前微信商户配置不一致")
                if child_column is not None and fields[child_column] not in ("", "0"):
                    raise ValueError("请使用普通商户的交易账单")
                payment_cents = parse_amount(value["订单金额"])
                refund_cents = parse_amount(value["申请退款金额"])
                payment_total += payment_cents
                refund_total += refund_cents
                financial = {}
                if financial_totals:
                    financial = {name: signed_amount(fields[index[name]]) if name == "手续费"
                                 else parse_amount(fields[index[name]]) for name in financial_totals}
                    for name, amount in financial.items():
                        financial_totals[name] += amount
                if value["公众账号ID"] != appid or value["交易类型"] != "JSAPI":
                    continue
                kind = value["交易状态"]
                trade_number, transaction_id = value["商户订单号"], value["微信订单号"]
                if value["货币种类"] != "CNY" or kind not in ("SUCCESS", "REFUND", "REVOKED"):
                    raise ValueError("交易状态或币种不受支持")
                if not ACCOUNT.fullmatch(trade_number) or not ACCOUNT.fullmatch(transaction_id) or transaction_id == "0":
                    raise ValueError("商户订单号或微信订单号无效")
                refund_number = refund_id = refund_state = None
                if kind == "REFUND":
                    refund_number, refund_id = value["商户退款单号"], value["微信退款单号"]
                    refund_state = value["退款状态"]
                    if not all(ACCOUNT.fullmatch(number) and number != "0" for number in (refund_number, refund_id)):
                        raise ValueError("退款单号无效")
                    if refund_state not in REFUND_STATES or refund_cents <= 0 or payment_cents != 0:
                        raise ValueError("退款状态或金额无效")
                elif kind == "SUCCESS" and (payment_cents <= 0 or refund_cents != 0):
                    raise ValueError("支付金额无效")
                key = (kind, refund_number or trade_number)
                if key in keys:
                    raise ValueError("存在重复的商户单号")
                keys.add(key)
                row: BillRow = {
                    "line": line, "trade_time": trade_time.isoformat(sep=" "), "kind": kind,
                    "trade_number": trade_number, "transaction_id": transaction_id, "refund_number": refund_number,
                    "refund_id": refund_id, "refund_state": refund_state,
                    "cents": payment_cents if kind == "SUCCESS" else refund_cents,
                }
                if financial and kind != "REVOKED":
                    principal = financial["应结订单金额" if kind == "SUCCESS" else "退款金额"]
                    fee = financial["手续费"] if kind == "SUCCESS" else -financial["手续费"]
                    if not 0 <= fee <= principal <= row["cents"]:
                        raise ValueError("应结金额或手续费无效")
                    row["settlement_cents"], row["fee_cents"] = principal, fee
                rows.append(row)
            except ValueError as exc:
                raise ValueError(f"第 {line} 行：{exc}") from exc
    except csv.Error as exc:
        raise ValueError("账单的 CSV 格式无效") from exc
    if not footer:
        raise ValueError("账单缺少汇总行")
    if count == 0:
        raise ValueError("账单没有明细，无法核验商户和账单日")
    return rows, count - len(rows)


def record_key(row: dict) -> str:
    return f"{row['kind']}:{row['refund_number'] or row['trade_number']}"


def known_other_account(order: ConsumerOrder, bill: WechatTradeBill) -> bool:
    return ((order.wx_pay_mchid is not None and order.wx_pay_mchid != bill.merchant_no)
            or (order.wx_pay_appid is not None and order.wx_pay_appid != bill.appid))


def compare_bill(db: Session, bill: WechatTradeBill):
    statement_rows = bill.rows
    order_ids = {UUID(row["trade_number"]) for row in statement_rows
                 if re.fullmatch(r"[0-9a-f]{32}", row["trade_number"])}
    refund_numbers = {row["refund_number"] for row in statement_rows if row["refund_number"]}
    refunds = {row.out_refund_no: row for row in db.scalars(select(RefundRecord).where(
        RefundRecord.out_refund_no.in_(refund_numbers),
    ))} if refund_numbers else {}
    order_ids.update(refund.consumer_order_id for refund in refunds.values())
    orders = {row.id.hex: row for row in db.scalars(select(ConsumerOrder).options(ORDER_FIELDS).where(
        ConsumerOrder.id.in_(order_ids),
    ))} if order_ids else {}

    payments = refund_requests = 0
    results = []
    for row in statement_rows:
        kind = row["kind"]
        order = orders.get(row["trade_number"])
        refund = refunds.get(row["refund_number"])
        issues = []
        pending = False
        local_cents = None
        local_status = None
        local_transaction_id = None
        local_refund_id = None
        local_order = order
        provider_at = None
        if kind == "REVOKED":
            issues.append("账单记录了撤销交易，请核对原交易")
        elif kind == "SUCCESS":
            payments += row["cents"]
            if order is None:
                issues.append("本地无对应订单")
            else:
                local_cents, local_status = int(order.total_amount * 100), order.status
                local_transaction_id, provider_at = order.wx_transaction_id, order.wx_paid_at
                if not (order.status == "paid" and order.paid_at and order.wx_transaction_id):
                    issues.append("本地付款尚未确认")
                if local_transaction_id and local_transaction_id != row["transaction_id"]:
                    issues.append("微信订单号不一致")
        else:
            refund_requests += row["cents"]
            if refund is None:
                issues.append("本地无对应退款单")
            else:
                local_order = orders.get(refund.consumer_order_id.hex)
                local_cents, local_status = refund.refund_cents, refund.state
                local_transaction_id, local_refund_id = refund.original_transaction_id, refund.wx_refund_id
                provider_at = refund.wx_accepted_at
                if refund.consumer_order_id.hex != row["trade_number"] or local_transaction_id != row["transaction_id"]:
                    issues.append("退款对应的原交易不一致")
                if local_refund_id != row["refund_id"]:
                    issues.append("微信退款单号缺失或不一致")
                verified = refund.state == "succeeded" and refund.verified_at is not None
                if row["refund_state"] == "SUCCESS" and not verified:
                    issues.append("本地退款成功尚未验签确认")
                elif row["refund_state"] == "PROCESSING" and not verified:
                    pending = True
                elif row["refund_state"] in ("FAIL", "CHANGE"):
                    issues.append("账单出具时退款失败或异常，请查单")
        if local_order is not None and known_other_account(local_order, bill):
            issues.append("本地交易归属其他商户或小程序")
            local_order = None
            refund = None
            local_cents = local_status = local_transaction_id = local_refund_id = provider_at = None
        if provider_at and provider_at.astimezone(SHANGHAI).date() != bill.bill_date:
            issues.append("账单日与微信侧交易时间不一致")
        if local_cents is not None and local_cents != row["cents"]:
            issues.append("金额不一致")
        outcome = "discrepancy" if issues else "pending" if pending else "matched"
        if pending:
            issues.append("账单出具时退款处理中，请查最新结果")
        results.append({
            **row, "source": "bill", "record_key": record_key(row), "missing": False,
            "local_order_id": str(local_order.id) if local_order else None,
            "local_refund_case_id": str(refund.after_sale_request_id) if refund else None,
            "local_transaction_id": local_transaction_id, "local_refund_id": local_refund_id,
            "wechat_time": provider_at.astimezone(SHANGHAI).isoformat() if provider_at else None,
            "local_cents": local_cents, "local_status": local_status, "outcome": outcome, "issues": issues,
        })
    results.extend(compare_local_transactions(db, bill, results))
    counts = Counter(row["outcome"] for row in results)
    return {
        "matched": counts["matched"], "pending": counts["pending"], "discrepancy": counts["discrepancy"],
        "payment_amount": display_amount(payments), "refund_requested_amount": display_amount(refund_requests),
    }, results


def on_bill_day(provider_at, fallback_at, start: datetime, end: datetime):
    return or_(and_(provider_at >= start, provider_at < end),
               and_(provider_at.is_(None), fallback_at >= start, fallback_at < end))


def compare_local_transactions(db: Session, bill: WechatTradeBill, reported: list[dict]) -> list[dict]:
    start = datetime.combine(bill.bill_date, time.min, tzinfo=SHANGHAI)
    end = start + timedelta(days=1)
    known_keys = {row["record_key"] for row in reported}
    payment_ids = {row["transaction_id"] for row in reported if row["kind"] == "SUCCESS"}
    refund_ids = {row["refund_id"] for row in reported if row["kind"] == "REFUND"}
    scope = (
        or_(ConsumerOrder.wx_pay_mchid.is_(None), ConsumerOrder.wx_pay_mchid == bill.merchant_no),
        or_(ConsumerOrder.wx_pay_appid.is_(None), ConsumerOrder.wx_pay_appid == bill.appid),
    )
    orders = db.scalars(select(ConsumerOrder).options(ORDER_FIELDS).where(
        *scope, ConsumerOrder.status == "paid", ConsumerOrder.paid_at.is_not(None),
        ConsumerOrder.wx_transaction_id.is_not(None),
        on_bill_day(ConsumerOrder.wx_paid_at, ConsumerOrder.paid_at, start, end),
    ).order_by(ConsumerOrder.id))
    refunds = db.execute(select(RefundRecord, ConsumerOrder).options(ORDER_FIELDS).join(
        ConsumerOrder, ConsumerOrder.id == RefundRecord.consumer_order_id,
    ).where(
        *scope, RefundRecord.state == "succeeded", RefundRecord.verified_at.is_not(None),
        RefundRecord.wx_refund_id.is_not(None), RefundRecord.original_transaction_id == ConsumerOrder.wx_transaction_id,
        on_bill_day(RefundRecord.wx_accepted_at, func.coalesce(RefundRecord.requested_at, RefundRecord.verified_at), start, end),
    ).order_by(RefundRecord.out_refund_no))
    results = []
    for order in orders:
        key = f"SUCCESS:{order.id.hex}"
        if key not in known_keys:
            results.append(local_difference(order, None, key, order.wx_transaction_id in payment_ids))
    for refund, order in refunds:
        key = f"REFUND:{refund.out_refund_no}"
        if key not in known_keys:
            results.append(local_difference(order, refund, key, refund.wx_refund_id in refund_ids))
    return results


def local_difference(order: ConsumerOrder, refund: RefundRecord | None, key: str, other_number: bool):
    if refund:
        provider_at = refund.wx_accepted_at
        reference_at = refund.requested_at or refund.verified_at
        local_cents, local_status = refund.refund_cents, refund.state
        kind, label = "REFUND", "退款"
    else:
        provider_at, reference_at = order.wx_paid_at, order.paid_at
        local_cents, local_status = int(order.total_amount * 100), order.status
        kind, label = "SUCCESS", "支付"
    account_confirmed = order.wx_pay_mchid is not None and order.wx_pay_appid is not None
    complete = provider_at is not None and account_confirmed
    missing = complete and not other_number
    if other_number:
        issue = f"账单中微信{label}单号相同，但商户单号不同"
    elif missing:
        issue = f"本地已核验的{label}未出现在这份账单"
    else:
        issue = "缺少微信侧交易时间或账号归属，请查单确认账单日"
    return {
        "line": None, "trade_time": (provider_at or reference_at).astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S"),
        "wechat_time": provider_at.astimezone(SHANGHAI).isoformat() if provider_at else None,
        "kind": kind, "trade_number": order.id.hex, "transaction_id": order.wx_transaction_id,
        "refund_number": refund.out_refund_no if refund else None, "refund_id": refund.wx_refund_id if refund else None,
        "refund_state": None, "cents": None, "source": "local", "record_key": key, "missing": missing,
        "local_order_id": str(order.id), "local_refund_case_id": str(refund.after_sale_request_id) if refund else None,
        "local_transaction_id": order.wx_transaction_id, "local_refund_id": refund.wx_refund_id if refund else None,
        "local_cents": local_cents, "local_status": local_status,
        "outcome": "discrepancy" if missing or other_number else "pending", "issues": [issue],
    }
