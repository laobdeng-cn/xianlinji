"""Verify import history and comparison against disposable database rows."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import func, select

import test_phase6c_db as fixtures
from app.db.session import SessionLocal
from app.models.order import ConsumerOrder
from app.models.refund import RefundEvent, RefundRecord
from app.models.wechat_trade_bill import WechatTradeBill
from test_wechat_trade_bills import APPID, BILL_DAY, MERCHANT_NO, bill_csv, bill_row


@unittest.skipUnless(os.getenv("XIANLINJI_RUN_DB_TESTS") == "1", "Disposable PostgreSQL only")
class WechatTradeBillDatabaseTests(unittest.TestCase):
    setUp = fixtures.Phase6CRefundTests.setUp
    payload = fixtures.Phase6CRefundTests.payload
    order = fixtures.Phase6CRefundTests.order
    paid_provider_data = fixtures.Phase6CRefundTests.paid_provider_data
    mark_verified_payment = fixtures.Phase6CRefundTests.mark_verified_payment
    stock = fixtures.Phase6CRefundTests.stock
    merchant_headers = fixtures.Phase6CRefundTests.merchant_headers
    platform_headers = fixtures.Phase6CRefundTests.platform_headers
    approved_case = fixtures.Phase6CRefundTests.approved_case
    configured = fixtures.Phase6CRefundTests.configured
    refund = fixtures.Phase6CRefundTests.refund

    path = "/api/v1/platform/wechat-trade-bills"

    def scope(self, merchant_no=MERCHANT_NO, appid=APPID):
        return patch("app.api.v1.routes.wechat_trade_bills.get_settings",
                     return_value=SimpleNamespace(wechat_pay_mchid=merchant_no, wechat_appid=appid))

    def upload(self, raw, headers, day=BILL_DAY):
        return self.client.post(self.path, headers=headers, data={"bill_date": str(day)},
                                files={"file": ("day.csv", raw, "text/csv")})

    def test_compares_payments_and_refunds_without_mutating_funds(self):
        paid, ticket = self.approved_case()
        pending = self.order()
        reviewer = self.platform_headers()
        settings_patch, gateway_patch = self.configured()
        with settings_patch, gateway_patch, patch.multiple(fixtures.FakeRefundGateway, fail_submit=False, bad_amount=False):
            submitted = self.client.post(f"/api/v1/platform/refunds/{ticket['id']}/submit", headers=reviewer)
            self.assertEqual(submitted.status_code, 200, submitted.text)
        refund = submitted.json()["refund"]
        self.assertEqual(refund["status"], "processing")
        with SessionLocal() as db:
            order = db.get(ConsumerOrder, UUID(paid["id"]))
            order.wx_pay_mchid, order.wx_pay_appid = MERCHANT_NO, APPID
            db.commit()
        paid_trade_no = UUID(paid["id"]).hex
        pending_trade_no = UUID(pending["id"]).hex
        raw = bill_csv(
            bill_row(trade=paid_trade_no, transaction=self.transaction),
            bill_row(trade=pending_trade_no, pay="24.99"),
            bill_row(trade=paid_trade_no, transaction=self.transaction, kind="REFUND", pay="0.00", refund="25.00",
                     refund_number=refund["out_refund_no"], refund_id="CI-RF-0000001", refund_state="PROCESSING"),
            bill_row(appid="wx-other-app"),
        )
        with self.scope():
            self.assertEqual(self.upload(raw, self.headers).status_code, 401)
            self.assertEqual(self.upload(raw, self.merchant_headers()).status_code, 401)
            imported = self.upload(raw, reviewer)
            self.assertEqual(imported.status_code, 201, imported.text)
            self.assertFalse(imported.json()["duplicate"])
            bill = imported.json()["bill"]
            self.assertEqual((bill["line_count"], bill["ignored_count"]), (3, 1))
            duplicate = self.upload(raw, reviewer)
            self.assertEqual(duplicate.status_code, 200, duplicate.text)
            self.assertTrue(duplicate.json()["duplicate"])
            self.assertEqual(duplicate.json()["bill"]["id"], bill["id"])
            report_url = self.path + "/" + bill["id"]
            response = self.client.get(report_url, headers=reviewer)
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(result["summary"], {
                "matched": 1, "pending": 1, "discrepancy": 1, "payment_amount": "49.99", "refund_requested_amount": "25.00",
            })
            self.assertEqual(result["total"], 2)
            self.assertIn("金额不一致", result["items"][0]["issues"])
            self.assertEqual(result["items"][1]["outcome"], "pending")
            self.assertNotIn("openid-must-not-be-stored", response.text)
            filtered = self.client.get(report_url, headers=reviewer, params={"outcome": "matched"})
            self.assertEqual(filtered.json()["items"][0]["trade_number"], paid_trade_no)
            export = self.client.get(report_url + "/differences.csv", headers=reviewer)
            self.assertEqual(export.status_code, 200, export.text)
            self.assertIn(pending_trade_no, export.text)
            self.assertIn("账单出具时退款处理中", export.text)
            self.assertEqual(self.client.get(report_url, headers=self.merchant_headers()).status_code, 401)
            self.assertEqual(self.client.get(report_url + "/differences.csv", headers=self.headers).status_code, 401)
        with self.scope(appid="wx-other-app"):
            self.assertEqual(self.client.get(report_url, headers=reviewer).status_code, 404)
        with SessionLocal() as db:
            record = db.get(WechatTradeBill, UUID(bill["id"]))
            self.assertNotIn("openid-must-not-be-stored", str(record.rows))
            self.assertEqual(db.get(ConsumerOrder, UUID(pending["id"])).status, "pending_payment")
            self.assertEqual(db.get(RefundRecord, UUID(refund["id"])).state, "processing")
            self.assertEqual(db.scalar(select(func.count(RefundEvent.id)).where(
                RefundEvent.refund_id == UUID(refund["id"]))), 2)

    def test_concurrent_imports_keep_one_record_and_bad_files_save_nothing(self):
        reviewer = self.platform_headers()
        raw = bill_csv(bill_row(trade=uuid4().hex))
        with self.scope():
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _: self.upload(raw, reviewer), range(2)))
            self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
            self.assertEqual(len({response.json()["bill"]["id"] for response in responses}), 1)
            bad = self.upload(bill_csv(bill_row(merchant_no="1900000002")), reviewer)
            self.assertEqual(bad.status_code, 422, bad.text)
            report_id = responses[0].json()["bill"]["id"]
            bad_day = self.upload(raw, reviewer, day=BILL_DAY.replace(day=19))
            self.assertEqual(bad_day.status_code, 409)
            record = self.client.get(self.path + "/" + report_id, headers=reviewer).json()
            self.assertIn("本地无对应订单", record["items"][0]["issues"])
        with self.scope(appid=None):
            self.assertFalse(self.client.get(self.path, headers=reviewer).json()["configured"])
            self.assertEqual(self.upload(raw, reviewer).status_code, 503)
