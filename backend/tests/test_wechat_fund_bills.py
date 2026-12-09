"""CSV parsing at cent precision without a live merchant account."""

import csv
import io
import unittest
from datetime import date
from decimal import Decimal

from app.services.wechat_fund_bills import parse_fund_bill
from app.services.wechat_trade_bills import display_amount, parse_bill
from test_wechat_trade_bills import APPID, COLUMNS, MERCHANT_NO, bill_row

DAY = date(2026, 10, 29)
FUND_COLUMNS = (
    "记账时间", "微信支付业务单号", "资金流水单号", "业务名称", "业务类型", "收支类型",
    "收支金额(元)", "账户结余（元）", "资金变更提交申请人", "备注", "业务凭证号",
)


def fund_row(day, business_id, flow_id, kind, direction, amount, cash, *, time="10:05:00"):
    return (f"{day} {time}", business_id, flow_id, kind, kind, direction, amount, cash,
            "private-operator", "private-remark", "=private-voucher")


def fund_csv(*rows, encoding="utf-8-sig", override_expense=None):
    handle = io.StringIO(newline="")
    writer = csv.writer(handle)
    writer.writerow(FUND_COLUMNS)
    for row in rows:
        writer.writerow(["`" + value for value in row])
    writer.writerow(["资金流水总笔数", "收入笔数", "收入金额", "支出笔数", "支出金额"])
    income = [Decimal(row[6]) for row in rows if row[5] == "收入"]
    expense = [Decimal(row[6]) for row in rows if row[5] == "支出"]
    writer.writerow([f"`{len(rows)}", f"`{len(income)}", f"`{sum(income):.2f}",
                     f"`{len(expense)}", f"`{sum(expense):.2f}" if override_expense is None else override_expense])
    return handle.getvalue().encode(encoding)


def financial_trade_csv(*rows, footer_fee=None):
    handle = io.StringIO(newline="")
    writer = csv.writer(handle)
    writer.writerow((*COLUMNS, "应结订单金额", "退款金额", "手续费"))
    for row in rows:
        writer.writerow(["`" + value for value in row])
    writer.writerow(["总交易单数", "订单总金额", "申请退款总金额", "应结订单总金额", "退款总金额", "手续费总金额"])
    sums = [sum(Decimal(row[pos]) for row in rows) for pos in (-5, -4, -3, -2, -1)]
    if footer_fee is not None:
        sums[-1] = Decimal(footer_fee)
    writer.writerow([f"`{len(rows)}", *(f"`{value:.2f}" for value in sums)])
    return handle.getvalue().encode("utf-8-sig")


class FundParserTests(unittest.TestCase):
    def test_balance_chain_in_either_file_order_and_sensitive_columns_are_omitted(self):
        entries = [
            fund_row(DAY, "WX1", "F1", "交易", "收入", "25.00", "35.00"),
            fund_row(DAY, "WX1", "F2", "扣除交易手续费", "支出", "0.15", "34.85"),
            fund_row(DAY, "RF1", "F3", "退还交易手续费", "收入", "0.07", "34.92", time="12:00:01"),
        ]
        for fixture in (entries, list(reversed(entries))):
            rows, totals = parse_fund_bill(fund_csv(*fixture, encoding="gb18030"), DAY)
            self.assertEqual(totals, dict(count=3, income_cents=2507, expense_cents=15, opening_cents=1000, closing_cents=3492))
            self.assertNotIn("private", str(rows))

    def test_rejects_wrong_day_invalid_summary_and_broken_balance(self):
        first = fund_row(DAY, "WX1", "F1", "交易", "收入", "25.00", "35.00")
        second = fund_row(DAY, "WX1", "F2", "扣除交易手续费", "支出", "0.15", "34.84")
        for raw, message in ((fund_csv(first, second), "结余"), (fund_csv(first, first), "重复"),
                             (fund_csv(first, override_expense="0.01"), "收支"), (fund_csv(), "没有明细")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                parse_fund_bill(raw, DAY)
        with self.assertRaisesRegex(ValueError, "记账时间"):
            parse_fund_bill(fund_csv(first), date(2026, 10, 28))

    def test_trade_preserves_settlement_and_signed_fee_and_checks_footer(self):
        payment = (*bill_row(DAY, trade="11" * 16), "20.00", "0.00", "0.12")
        refund = (*bill_row(DAY, kind="REFUND", trade="11" * 16, refund_number="XLJ001", refund_id="RF001",
                            refund_state="SUCCESS", pay="0.00", refund="12.50"), "0.00", "10.00", "-0.06")
        rows, _ = parse_bill(financial_trade_csv(payment, refund), DAY, MERCHANT_NO, APPID)
        self.assertEqual([(row["settlement_cents"], row["fee_cents"]) for row in rows], [(2000, 12), (1000, 6)])
        self.assertEqual(display_amount(-6), "-0.06")
        with self.assertRaisesRegex(ValueError, "手续费总金额"):
            parse_bill(financial_trade_csv(payment, refund, footer_fee="0.12"), DAY, MERCHANT_NO, APPID)
