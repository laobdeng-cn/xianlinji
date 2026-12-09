import csv
import io
import unittest
from datetime import date
from decimal import Decimal

from app.services.wechat_trade_bills import parse_bill

MERCHANT_NO = "1900000001"
APPID = "wx0123456789abcdef"
BILL_DAY = date(2026, 10, 20)
COLUMNS = (
    "交易时间", "公众账号ID", "商户号", "特约商户号", "微信订单号", "商户订单号", "用户标识",
    "交易类型", "交易状态", "货币种类", "微信退款单号", "商户退款单号", "退款状态",
    "商品名称", "订单金额", "申请退款金额",
)


def bill_row(day=BILL_DAY, *, trade="0" * 32, transaction="4200000008201712143733500001",
             appid=APPID, merchant_no=MERCHANT_NO, child="0", trade_type="JSAPI",
             kind="SUCCESS", pay="25.00", refund="0.00",
             refund_number="0", refund_id="0", refund_state=""):
    return (
        f"{day} 18:21:05", appid, merchant_no, child, transaction, trade, "openid-must-not-be-stored",
        trade_type, kind, "CNY", refund_id, refund_number, refund_state, "小番茄, 500 克", pay, refund,
    )


def bill_csv(*rows, encoding="utf-8-sig", footer_count=None) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(["`" + field for field in row])
    writer.writerow(["总交易单数", "订单总金额", "申请退款总金额"])
    count = len(rows) if footer_count is None else footer_count
    writer.writerow([
        f"`{count}", f"`{sum(Decimal(row[-2]) for row in rows):.2f}",
        f"`{sum(Decimal(row[-1]) for row in rows):.2f}",
    ])
    return output.getvalue().encode(encoding)


class TradeBillParserTests(unittest.TestCase):
    def test_accepts_bom_and_gb18030_preserves_ids_and_excludes_other_applications(self):
        refund = bill_row(kind="REFUND", pay="0.00", refund="2.99", refund_number="XLJ123456",
                          refund_id="00431000002025204001", refund_state="PROCESSING")
        other = bill_row(appid="wx-other")
        for encoding in ("utf-8-sig", "gb18030"):
            with self.subTest(encoding=encoding):
                rows, ignored = parse_bill(bill_csv(bill_row(), refund, other, encoding=encoding), BILL_DAY, MERCHANT_NO, APPID)
                self.assertEqual(ignored, 1)
                self.assertEqual([row["cents"] for row in rows], [2500, 299])
                self.assertEqual(rows[1]["refund_id"], "00431000002025204001")
                self.assertNotIn("openid-must-not-be-stored", str(rows))
                self.assertNotIn("小番茄", str(rows))

    def test_fails_closed_on_wrong_date_merchant_submerchant_or_unrecognized_csv(self):
        cases = [
            (bill_csv(bill_row(day=date(2026, 10, 21))), "账单日"),
            (bill_csv(bill_row(merchant_no="1900000002")), "商户号"),
            (bill_csv(bill_row(child="1900000003")), "普通商户"),
            (b"unexpected,columns\n", "ALL"),
            (bill_csv(bill_row(trade="=2+3")), "无效"),
            (bill_csv(), "无法核验商户和账单日"),
        ]
        for raw, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                parse_bill(raw, BILL_DAY, MERCHANT_NO, APPID)

    def test_other_apps_can_prove_the_bill_scope_for_reverse_check(self):
        self.assertEqual(parse_bill(bill_csv(bill_row(appid="wx-other")), BILL_DAY, MERCHANT_NO, APPID), ([], 1))
        refund_only = bill_csv(bill_row()).replace("退款状态,".encode(), "退款状态,退款成功时间,".encode(), 1)
        with self.assertRaisesRegex(ValueError, "退款专用账单"):
            parse_bill(refund_only, BILL_DAY, MERCHANT_NO, APPID)

    def test_rejects_incomplete_or_duplicate_rows(self):
        cases = [
            (bill_csv(bill_row(), footer_count=2), "笔数或金额"),
            (bill_csv(bill_row(), bill_row()), "重复"),
            (bill_csv(bill_row()).replace(b"`25.00,`0.00\r\n", b"`24.00,`0.00\r\n", 1), "笔数或金额"),
            (bill_csv(bill_row()).splitlines(keepends=True)[0], "缺少汇总"),
        ]
        for raw, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                parse_bill(raw, BILL_DAY, MERCHANT_NO, APPID)
