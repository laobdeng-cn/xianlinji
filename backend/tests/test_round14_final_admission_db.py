"""Round 14 final admission behavioral regression suite.

Covers:
1. Multi-store first-dispatch missing wx_transaction_id:
   - Store 1 ships while Store 2 is still awaiting_fulfillment -> immediately creates ONE
     needs_review report visible in GET /platform/wechat-shipping (consistent with sync_view).
   - Recheck while tx missing -> 409; recheck after tx backfilled but Store 2 unshipped -> 409.
   - Store 2 ships -> transitions to queued and uploads ONCE across repeated worker ticks.
2. P0-04 parent-order cumulative & equal-ledger refund audit (Codex synthetic sample):
   - Wallet paid 10 yuan, two succeeded 6-yuan wallet refunds (12 yuan total), wallet refund
     ledger only 6 yuan -> flags order_wallet_over_refunded AND order_wallet_ledger_mismatch.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase5_p1 import ConsumerWalletLedger
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.scripts import report_wechat_shipping
from app.scripts.audit_legacy_refund_splits import collect_legacy_refund_audit
from app.services.shipping_reports import enqueue_shipping_report, sync_view

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_two_store_base():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        admin = User(
            email=f"r14-admin-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十四轮管理员", is_active=True, is_platform_admin=True,
        )
        owner = User(
            email=f"r14-owner-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十四轮店主", is_active=True,
        )
        buyer = User(wechat_openid=f"wx-r14-b-{suffix}", nickname="十四轮会员", is_active=True)
        db.add_all([admin, owner, buyer])
        db.flush()
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"十四轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        s1 = Store(merchant_id=merchant.id, name=f"十四轮一店-{suffix}", slug=f"r14-s1-{suffix}", status="active")
        s2 = Store(merchant_id=merchant.id, name=f"十四轮二店-{suffix}", slug=f"r14-s2-{suffix}", status="active")
        cat = Category(name=f"十四轮分类-{suffix}", slug=f"r14-cat-{suffix}")
        db.add_all([s1, s2, cat])
        db.flush()
        p1 = Product(
            store_id=s1.id, category_id=cat.id, sku=f"R14-P1-{suffix}", name="十四轮鲜果1",
            unit="盒", price=Decimal("5.00"), stock_quantity=20, status="on_sale", review_status="approved",
        )
        p2 = Product(
            store_id=s2.id, category_id=cat.id, sku=f"R14-P2-{suffix}", name="十四轮鲜果2",
            unit="盒", price=Decimal("5.00"), stock_quantity=20, status="on_sale", review_status="approved",
        )
        db.add_all([p1, p2])
        db.commit()
        return {
            "suffix": suffix,
            "buyer_id": buyer.id,
            "s1_id": s1.id,
            "s2_id": s2.id,
            "p1_id": p1.id,
            "p2_id": p2.id,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
        }


def test_r14_multistore_first_dispatch_missing_tx_creates_needs_review_and_uploads_only_after_all_ship(monkeypatch):
    fx = _seed_two_store_base()
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(get_settings(), "wechat_shipping_enabled", True)

    with SessionLocal() as db:
        parent = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r14-ms-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("10.00"),
            wallet_applied_cents=300, wallet_principal_cents=300, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            payment_initiated_at=now, recipient_name="多店买家", recipient_phone="13800138140",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路14号",
        )
        db.add(parent)
        db.flush()
        mo1 = MerchantOrder(
            consumer_order_id=parent.id, store_id=fx["s1_id"], store_name_snapshot="十四轮一店",
            status="shipped", subtotal_amount=Decimal("5.00"),
            shipping_carrier="中通快递", shipping_provider_code="ZTO", shipping_tracking=f"ZTO1{fx['suffix']}",
            shipped_at=now,
        )
        mo2 = MerchantOrder(
            consumer_order_id=parent.id, store_id=fx["s2_id"], store_name_snapshot="十四轮二店",
            status="awaiting_fulfillment", subtotal_amount=Decimal("5.00"),
        )
        db.add_all([mo1, mo2])
        db.flush()
        db.add_all([
            OrderItem(
                merchant_order_id=mo1.id, product_id=fx["p1_id"], product_name_snapshot="十四轮鲜果1",
                product_sku_snapshot=f"R14-P1-{fx['suffix']}", unit_snapshot="盒", unit_price=Decimal("5.00"),
                quantity=1, shipped_quantity=1, line_total=Decimal("5.00"),
            ),
            OrderItem(
                merchant_order_id=mo2.id, product_id=fx["p2_id"], product_name_snapshot="十四轮鲜果2",
                product_sku_snapshot=f"R14-P2-{fx['suffix']}", unit_snapshot="盒", unit_price=Decimal("5.00"),
                quantity=1, line_total=Decimal("5.00"),
            ),
        ])
        db.flush()

        # Store 1 dispatches while Store 2 is still awaiting_fulfillment -> MUST create unique needs_review row!
        enqueue_shipping_report(db, parent)
        db.commit()
        assert sync_view(db, parent)["status"] == "needs_review"
        rep = db.get(WechatShippingReport, parent.id)
        assert rep is not None
        assert rep.status == "needs_review"
        assert rep.last_code == "missing_wx_transaction_id"
        parent_id, mo2_id = parent.id, mo2.id

    client = TestClient(app)
    # Platform queue MUST display this needs_review record immediately after Store 1 dispatches
    q_resp = client.get("/api/v1/platform/wechat-shipping?status=needs_review&limit=100", headers=fx["admin_h"])
    assert q_resp.status_code == 200
    assert any(it["order_id"] == str(parent_id) and it["last_code"] == "missing_wx_transaction_id" for it in q_resp.json()["items"])

    # Recheck while tx is still missing -> 409
    r_miss = client.post(f"/api/v1/platform/wechat-shipping/{parent_id}/recheck", headers=fx["admin_h"])
    assert r_miss.status_code == 409

    # Backfill wx_transaction_id while Store 2 is STILL unshipped -> recheck MUST still reject (409) & worker uploads 0
    with SessionLocal() as db:
        parent = db.get(ConsumerOrder, parent_id)
        parent.wx_transaction_id = f"wx-r14-ok-{fx['suffix']}"
        db.commit()
    r_partial = client.post(f"/api/v1/platform/wechat-shipping/{parent_id}/recheck", headers=fx["admin_h"])
    assert r_partial.status_code == 409

    # Now Store 2 ships -> enqueue_shipping_report transitions the record to queued and uploads ONCE!
    with SessionLocal() as db:
        parent = db.get(ConsumerOrder, parent_id)
        mo2 = db.get(MerchantOrder, mo2_id)
        mo2.status = "shipped"
        mo2.shipping_carrier = "韵达快递"
        mo2.shipping_provider_code = "YD"
        mo2.shipping_tracking = f"YD2{fx['suffix']}"
        mo2.shipped_at = now
        enqueue_shipping_report(db, parent)
        db.commit()
        rep = db.get(WechatShippingReport, parent_id)
        assert rep.status == "queued"
        assert rep.last_code is None

    uploads: list[dict] = []

    class FakeGateway:
        def get_order(self, tx_id: str):
            return {
                "transaction_id": tx_id,
                "merchant_trade_no": parent_id.hex,
                "openid": f"wx-r14-b-{fx['suffix']}",
                "order_state": 1,
            }

        def upload(self, payload: dict):
            uploads.append(payload)

    res1 = report_wechat_shipping.run_once(limit=10, target_order_id=parent_id, gateway=FakeGateway())
    assert res1 == {"synced": 1}
    assert len(uploads) == 1
    assert len(uploads[0]["shipping_list"]) == 2
    res2 = report_wechat_shipping.run_once(limit=10, target_order_id=parent_id, gateway=FakeGateway())
    assert res2 == {}
    assert len(uploads) == 1


def test_r14_parent_order_refund_audit_catches_cumulative_over_refund_and_ledger_gap():
    fx = _seed_two_store_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        # Codex synthetic sample: wallet paid 10 yuan (1000 cents), two 6-yuan refunds (1200 cents total), ledger only 600 cents
        co = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r14-rf-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("10.00"),
            wallet_applied_cents=1000, wallet_principal_cents=1000, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="汇总审计", recipient_phone="13800138141",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路14号",
        )
        db.add(co)
        db.flush()
        mo1 = MerchantOrder(
            consumer_order_id=co.id, store_id=fx["s1_id"], store_name_snapshot="十四轮一店",
            status="completed", subtotal_amount=Decimal("6.00"),
        )
        mo2 = MerchantOrder(
            consumer_order_id=co.id, store_id=fx["s2_id"], store_name_snapshot="十四轮二店",
            status="completed", subtotal_amount=Decimal("4.00"),
        )
        db.add_all([mo1, mo2])
        db.flush()
        a1 = AfterSaleRequest(
            merchant_order_id=mo1.id, consumer_user_id=fx["buyer_id"], kind="refund_only",
            status="approved_pending_refund", reason="单1退6元", requested_amount=Decimal("6.00"),
        )
        a2 = AfterSaleRequest(
            merchant_order_id=mo2.id, consumer_user_id=fx["buyer_id"], kind="refund_only",
            status="approved_pending_refund", reason="单2退6元", requested_amount=Decimal("6.00"),
        )
        db.add_all([a1, a2])
        db.flush()
        db.add_all([
            RefundRecord(
                after_sale_request_id=a1.id, consumer_order_id=co.id,
                out_refund_no=f"r14w1{fx['suffix']}", original_transaction_id=f"wallet:{co.id.hex}",
                total_cents=1000, refund_cents=600, wechat_refund_cents=0, wallet_refund_cents=600,
                wallet_principal_refund_cents=600, wallet_bonus_refund_cents=0,
                state="succeeded", verified_at=now,
            ),
            RefundRecord(
                after_sale_request_id=a2.id, consumer_order_id=co.id,
                out_refund_no=f"r14w2{fx['suffix']}", original_transaction_id=f"wallet:{co.id.hex}",
                total_cents=1000, refund_cents=600, wechat_refund_cents=0, wallet_refund_cents=600,
                wallet_principal_refund_cents=600, wallet_bonus_refund_cents=0,
                state="succeeded", verified_at=now,
            ),
            ConsumerWalletLedger(
                user_id=fx["buyer_id"], kind="refund", delta_cents=600,
                balance_after_cents=600, reference_id=str(co.id), note="仅入账一笔6元",
            ),
        ])
        db.commit()
        co_id = str(co.id)

    report = collect_legacy_refund_audit()
    order_hits = [row for row in report["order_discrepancies"] if row["consumer_order_id"] == co_id]
    assert len(order_hits) == 1
    issues = order_hits[0]["issues"]
    assert any("order_wallet_over_refunded(sum=1200,applied=1000)" in x for x in issues)
    assert any("order_wallet_ledger_mismatch(sum_wallet_refund=1200,ledger_total=600)" in x for x in issues)
