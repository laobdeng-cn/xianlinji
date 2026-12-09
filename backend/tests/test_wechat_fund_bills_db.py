"""Scoped imports and funds reconciliation using official-format offline fixtures."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.wechat_trade_bill import WechatTradeBill
from test_wechat_fund_bills import DAY, financial_trade_csv, fund_csv, fund_row
from test_wechat_trade_bills import APPID, MERCHANT_NO, bill_row
import test_wechat_trade_bills_db as fixtures


@unittest.skipUnless(os.getenv("XIANLINJI_RUN_DB_TESTS") == "1", "Disposable PostgreSQL only")
class FundDatabaseTests(unittest.TestCase):
    fixture = fixtures.WechatTradeBillDatabaseTests
    setUp = fixture.setUp
    platform_headers = fixture.platform_headers
    merchant_headers = fixture.merchant_headers
    path = "/api/v1/platform/wechat-fund-bills"
    trade = fixture.path

    def scope(self, appid=APPID):
        return patch("app.api.v1.routes.wechat_trade_bills.get_settings", return_value=SimpleNamespace(
            wechat_pay_mchid=MERCHANT_NO, wechat_appid=appid,
        ))

    def upload(self, url, raw, header, day=DAY, merchant=MERCHANT_NO, account="BASIC"):
        return self.client.post(url, headers=header, files={"file": ("day.csv", raw, "text/csv")}, data={
            "bill_date": str(day), "merchant_no": merchant, "account_type": account,
        })

    def report(self, url, header, outcome="all"):
        response = self.client.get(url, headers=header, params={"outcome": outcome})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_incomplete_booking_days_are_pending_and_adjacent_balance_is_checked(self):
        reviewer = self.platform_headers()
        day = DAY + timedelta(days=10)
        earlier = day - timedelta(days=2)
        previous = day - timedelta(days=1)
        trade = financial_trade_csv((*bill_row(earlier, trade=uuid4().hex, transaction="PAY-GAP"), "25.00", "0.00", "0.15"))
        with self.scope():
            self.assertEqual(self.upload(self.trade, trade, reviewer, earlier).status_code, 201)
            raw = fund_csv(fund_row(day, "CHARGE", "CH1", "充值", "收入", "10.00", "20.00"))
            added = self.upload(self.path, raw, reviewer, day)
            url = self.path + "/" + added.json()["bill"]["id"]
            result = self.report(url, reviewer)
            self.assertEqual(result["totals"]["continuity"], "unknown")
            gap = next(row for row in result["items"] if row["business_id"] == "PAY-GAP")
            self.assertEqual((gap["outcome"], gap["missing"]), ("pending", False))
            prior = fund_csv(fund_row(previous, "CHARGE-2", "CH2", "充值", "收入", "5.00", "5.00"))
            self.assertEqual(self.upload(self.path, prior, reviewer, previous).status_code, 201)
            gap = next(row for row in self.report(url, reviewer, "discrepancy")["items"] if row["kind"] == "balance")
            self.assertEqual((gap["expected_principal"], gap["posted_principal"]), (500, 1000))

    def test_cross_day_payment_two_partial_refunds_and_missing_fee(self):
        reviewer = self.platform_headers()
        previous = DAY - timedelta(days=1)
        payment = (*bill_row(previous, trade="01" * 16, transaction="PAY1"), "25.00", "0.00", "0.15")
        missing = (*bill_row(DAY, trade="03" * 16, transaction="PAY-MISSING"), "25.00", "0.00", "0.15")
        earlier = (*bill_row(previous, kind="REFUND", transaction="PAY1", trade="01" * 16, refund_number="XLJ1",
                             refund_id="REF1", refund_state="SUCCESS", pay="0.00", refund="12.50"), "0.00", "12.50", "-0.07")
        later = (*bill_row(DAY, kind="REFUND", transaction="PAY1", trade="01" * 16, refund_number="XLJ2",
                           refund_id="REF2", refund_state="SUCCESS", pay="0.00", refund="12.50"), "0.00", "12.50", "-0.07")
        initial = fund_csv(fund_row(previous, "TOP1", "F0", "充值", "收入", "10.00", "10.00"))
        current = fund_csv(
            fund_row(DAY, "PAY1", "F1", "交易", "收入", "25.00", "35.00"),
            fund_row(DAY, "REF1", "F2", "退款", "支出", "12.50", "22.50"),
            fund_row(DAY, "REF1", "F3", "退还交易手续费", "收入", "0.07", "22.57"),
            fund_row(DAY, "REF2", "F4", "退款", "支出", "12.43", "10.14"),
        )
        with self.scope():
            for day, source in ((previous, financial_trade_csv(payment, earlier)), (DAY, financial_trade_csv(missing, later))):
                self.assertEqual(self.upload(self.trade, source, reviewer, day).status_code, 201)
            self.assertEqual(self.upload(self.path, initial, reviewer, previous).status_code, 201)
            created = self.upload(self.path, current, reviewer)
            self.assertEqual(created.status_code, 201, created.text)
            url = self.path + "/" + created.json()["bill"]["id"]
            report = self.report(url, reviewer)
            rows = {row["record_key"]: row for row in report["items"]}
            self.assertEqual(report["totals"]["continuity"], "verified")
            self.assertEqual((report["totals"]["matched"], report["totals"]["missing"]), (2, 2))
            self.assertEqual(report["totals"]["fee_credits_cents"], 7)
            self.assertEqual(rows["refund:REF1"]["refund_number"], "XLJ1")
            self.assertEqual(rows["refund:REF1"]["posted_fee"], 7)
            self.assertEqual(rows["refund:REF2"]["refund_number"], "XLJ2")
            self.assertEqual(rows["refund:REF2"]["fee_treatment"], "refund_net")
            self.assertIsNone(rows["refund:REF2"]["posted_fee"])
            self.assertEqual(rows["payment:PAY1"]["posted_principal"], 2500)
            self.assertEqual(rows["payment:PAY1"]["issues"], ["未找到手续费流水"])
            self.assertNotIn("private", str(report))
            result = self.client.get(url + "/differences.csv", headers=reviewer)
            self.assertEqual(result.status_code, 200)
            self.assertIn("PAY-MISSING", result.text)
            self.assertNotIn("REF2", result.text)

    def test_review_survives_correction_and_duplicate_upload(self):
        reviewer = self.platform_headers()
        day = DAY - timedelta(days=3)
        tx = "TX-AUDIT"
        source = financial_trade_csv((*bill_row(day, trade=uuid4().hex, transaction=tx), "25.00", "0.00", "0.15"))
        incoming = fund_row(day, tx, "X1", "交易", "收入", "25.00", "35.00")
        wrong = fund_csv(incoming, fund_row(day, tx, "X2", "扣除交易手续费", "支出", "0.20", "34.80"))
        corrected = fund_csv(incoming, fund_row(day, tx, "X2", "扣除交易手续费", "支出", "0.15", "34.85"))
        with self.scope():
            trade = self.upload(self.trade, source, reviewer, day).json()["bill"]
            # A previous installation retained the trade but omitted the fee fields.
            with SessionLocal() as db:
                old = db.scalar(select(WechatTradeBill).where(WechatTradeBill.file_sha256 == trade["file_sha256"]))
                old.rows = [{k: v for k, v in row.items() if k not in ("fee_cents", "settlement_cents")} for row in old.rows]
                db.commit()
            self.assertEqual(self.upload(self.trade, source, reviewer, day).json()["bill"]["id"], trade["id"])

            self.assertEqual(self.upload(self.path, wrong, reviewer, day, merchant="1900000099").status_code, 422)
            self.assertEqual(self.upload(self.path, wrong, reviewer, day, account="FEES").status_code, 422)
            self.assertEqual(self.upload(self.path, wrong, self.merchant_headers(), day).status_code, 401)
            with ThreadPoolExecutor(max_workers=2) as pool:
                imports = list(pool.map(lambda _: self.upload(self.path, wrong, reviewer, day), range(2)))
            self.assertEqual(sorted(reply.status_code for reply in imports), [200, 201])
            self.assertEqual(imports[0].json()["bill"]["id"], imports[1].json()["bill"]["id"])
            first = self.path + "/" + imports[0].json()["bill"]["id"]
            suffix = "/reviews/" + quote("payment:" + tx, safe="")

            def decide(url, row, action):
                return self.client.post(url + suffix, headers=reviewer, json={
                    "action": action, "note": "已完成资金凭据核查",
                    "revision": row["review"]["revision"], "evidence_hash": row["review"]["evidence_hash"],
                })

            row, = self.report(first, reviewer)["items"]
            self.assertEqual((row["outcome"], row["posted_fee"], row["expected_fee"]), ("discrepancy", 20, 15))
            self.assertEqual(decide(first, row, "start").status_code, 201)
            self.assertEqual(decide(first, row, "start").status_code, 409)
            second = self.path + "/" + self.upload(self.path, corrected, reviewer, day).json()["bill"]["id"]
            row, = self.report(second, reviewer, "attention")["items"]
            self.assertEqual((row["outcome"], row["review"]["status"]), ("matched", "reviewing"))
            self.assertEqual(decide(first, row, "close").status_code, 409)
            self.assertEqual(decide(second, row, "close").status_code, 201)
            audit = self.client.get(second + suffix, headers=reviewer).json()["items"]
            self.assertEqual([event["action"] for event in audit], ["close", "start"])
        with self.scope(appid="wx-unrelated"):
            self.assertEqual(self.client.get(second, headers=reviewer).status_code, 404)
