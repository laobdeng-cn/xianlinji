"""Round 13 final closure behavioral regression suite.

Covers every remaining finding from the 5th independent audit (bfede76):
1. R4-P0-01 / R3-P0-02 / P1-05: Presale quota attribution across orders, pickup cards & gifts;
   legacy untagged unpaid order cancellation never releases quota owned by a redeemed pickup card;
   gift cancellation releases strictly its own presale_reserved_qty even after is_presale is toggled off.
2. R4-P1-03 / P1-08: First dispatch on a paid positive-cash order missing wx_transaction_id immediately
   creates a durable needs_review shipping report (sync_view -> needs_review, never disabled),
   pure-wallet zero-cash stays not_applicable, and backfilling wx_transaction_id requeues once and never duplicates.
3. Platform pickup-reservations filter vs display consistency: overdue reserved rows appear under
   status=expired and NEVER under status=reserved.
4. Platform pickup-reservations real pagination with 101 & 51 rows (offset=50, offset=100) and last-page
   resolution step-back semantics.
5. Consumer GET /consumer/pickup-reservations?client_request_id=... exact lookup beyond 30 newer rows.
6. P0-04 read-only legacy refund split audit script detects split mismatches without modifying the DB.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_platform_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_membership import ConsumerMembership
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.phase4_growth import GiftOrder
from app.models.phase5_p1 import RedemptionCard
from app.models.phase6_p2 import PickupPoint, PickupReservation
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shipping import WechatShippingReport
from app.scripts import report_wechat_shipping
from app.scripts.audit_legacy_refund_splits import collect_legacy_refund_audit
from app.services.checkout import close_unpaid_order
from app.services.shipping_reports import enqueue_shipping_report, sync_view

pytestmark = pytest.mark.skipif(
    os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1",
    reason="Requires PostgreSQL + Redis (XIANLINJI_RUN_DB_TESTS=1)",
)


def _seed_r13_base():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin = User(
            email=f"r13-admin-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十三轮管理员", is_active=True, is_platform_admin=True,
        )
        owner = User(
            email=f"r13-owner-{suffix}@example.test", password_hash=hash_password("Pass1234!"),
            nickname="十三轮店主", is_active=True,
        )
        buyer = User(wechat_openid=f"wx-r13-b-{suffix}", nickname="十三轮会员", is_active=True)
        db.add_all([admin, owner, buyer])
        db.flush()
        db.add(ConsumerMembership(
            user_id=buyer.id, status="active", activated_at=now,
            expires_at=now + timedelta(days=365), invite_quota=5, invites_used=0,
        ))
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"十三轮农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"十三轮鲜果店-{suffix}", slug=f"r13-{suffix}", status="active")
        cat = Category(name=f"十三轮鲜果-{suffix}", slug=f"r13-cat-{suffix}")
        db.add_all([store, cat])
        db.flush()
        prod = Product(
            store_id=store.id, category_id=cat.id, sku=f"R13-P-{suffix}", name="十三轮预售鲜果",
            unit="盒", price=Decimal("10.00"), stock_quantity=50, status="on_sale", review_status="approved",
            is_presale=True, presale_limit=20, presale_sold_count=0,
        )
        point = PickupPoint(
            store_id=store.id, name="十三轮自提点", district="翠屏区", address="翠屏路13号",
            pickup_hours="09:00-19:00", contact_name="周站长", contact_phone="13900001313", is_active=True,
        )
        db.add_all([prod, point])
        db.commit()
        return {
            "suffix": suffix,
            "buyer_id": buyer.id,
            "store_id": store.id,
            "prod_id": prod.id,
            "point_id": point.id,
            "admin_h": {"Authorization": f"Bearer {create_platform_access_token(admin.id)[0]}"},
            "buyer_h": {"Authorization": f"Bearer {create_consumer_token(buyer.id)[0]}"},
        }


def test_r13_presale_pickup_card_and_gift_tracking_protects_quota_from_legacy_order_close(monkeypatch):
    fx = _seed_r13_base()
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(get_settings(), "social_gift_enabled", True)

    with SessionLocal() as db:
        # 1. Legacy unpaid order (3 units, presale_reserved_qty=0) created before presale
        legacy_co = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r13-leg-{fx['suffix']}",
            status="pending_payment", fulfillment_mode="delivery", total_amount=Decimal("30.00"),
            expires_at=now + timedelta(minutes=30), recipient_name="旧单", recipient_phone="13800138130",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路13号",
        )
        db.add(legacy_co)
        db.flush()
        legacy_mo = MerchantOrder(
            consumer_order_id=legacy_co.id, store_id=fx["store_id"], store_name_snapshot="十三轮鲜果店",
            status="pending_payment", subtotal_amount=Decimal("30.00"),
        )
        db.add(legacy_mo)
        db.flush()
        db.add(OrderItem(
            merchant_order_id=legacy_mo.id, product_id=fx["prod_id"], product_name_snapshot="十三轮预售鲜果",
            product_sku_snapshot=f"R13-P-{fx['suffix']}", unit_snapshot="盒", unit_price=Decimal("10.00"),
            quantity=3, presale_reserved_qty=0, line_total=Decimal("30.00"),
        ))
        card = RedemptionCard(
            batch_name="R13-BATCH", card_code=f"R13C{fx['suffix'][:8].upper()}",
            store_id=fx["store_id"], product_id=fx["prod_id"], product_name="十三轮预售鲜果",
            quantity=3, status="unused", expires_at=now + timedelta(days=30),
        )
        db.add(card)
        db.commit()
        legacy_co_id = legacy_co.id
        card_code = card.card_code

    client = TestClient(app)
    # 2. Redeem pickup card for 3 units -> consumes 3 presale quota and records card.presale_reserved_qty=3
    redeem_resp = client.post(
        f"/api/v1/consumer/redemption-cards/{card_code}/redeem",
        headers=fx["buyer_h"],
        json={
            "recipient_name": "提货人",
            "recipient_phone": "13800138131",
            "recipient_address": "宜宾市翠屏区13号",
        },
    )
    assert redeem_resp.status_code == 200, redeem_resp.text

    with SessionLocal() as db:
        prod = db.get(Product, fx["prod_id"])
        card_row = db.scalar(select(RedemptionCard).where(RedemptionCard.card_code == card_code))
        assert prod.presale_sold_count == 3
        assert card_row.presale_reserved_qty == 3

        # 3. Closing legacy untagged unpaid order MUST NOT touch the 3 quota owned by the pickup card
        co = db.get(ConsumerOrder, legacy_co_id)
        close_unpaid_order(db, co, expired=False)
        db.commit()
        db.refresh(prod)
        assert prod.presale_sold_count == 3

    # 4. Create gift order (2 units) during presale -> presale_sold_count=5, gift.presale_reserved_qty=2
    gift_resp = client.post(
        "/api/v1/consumer/gifts",
        headers=fx["buyer_h"],
        json={"product_id": str(fx["prod_id"]), "quantity": 2, "blessing_text": "节气好礼"},
    )
    assert gift_resp.status_code == 201, gift_resp.text
    gift_code = gift_resp.json()["gift_code"]

    # Turn OFF is_presale on the product BEFORE cancelling the gift, then cancel gift:
    # must still release strictly gift.presale_reserved_qty (2) and leave card's 3 intact!
    with SessionLocal() as db:
        prod = db.get(Product, fx["prod_id"])
        assert prod.presale_sold_count == 5
        gift_row = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == gift_code))
        assert gift_row.presale_reserved_qty == 2
        prod.is_presale = False
        db.commit()

    cancel_resp = client.post(f"/api/v1/consumer/gifts/{gift_code}/cancel", headers=fx["buyer_h"])
    assert cancel_resp.status_code == 200, cancel_resp.text
    with SessionLocal() as db:
        prod = db.get(Product, fx["prod_id"])
        gift_row = db.scalar(select(GiftOrder).where(GiftOrder.gift_code == gift_code))
        assert prod.presale_sold_count == 3
        assert gift_row.presale_reserved_qty == 0


def test_r13_first_dispatch_missing_wx_tx_creates_needs_review_and_requeues_once_after_backfill(monkeypatch):
    fx = _seed_r13_base()
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(get_settings(), "wechat_shipping_enabled", True)

    with SessionLocal() as db:
        # Pure wallet order (10 yuan total, 10 yuan wallet -> 0 cash)
        pw_co = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r13-pw-{fx['suffix']}",
            status="paid", fulfillment_mode="pickup", total_amount=Decimal("10.00"),
            wallet_applied_cents=1000, wallet_principal_cents=1000, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            payment_initiated_at=now, recipient_name="纯储值", recipient_phone="13800138132",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路13号",
        )
        # Paid mixed order (10 yuan total, 3 yuan wallet -> 7 yuan cash) MISSING wx_transaction_id & NO pre-existing report
        mix_co = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r13-mix-{fx['suffix']}",
            status="paid", fulfillment_mode="pickup", total_amount=Decimal("10.00"),
            wallet_applied_cents=300, wallet_principal_cents=300, wallet_bonus_cents=0,
            wx_transaction_id=None, expires_at=now + timedelta(minutes=30), paid_at=now,
            payment_initiated_at=now, recipient_name="缺号单", recipient_phone="13800138133",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路13号",
        )
        db.add_all([pw_co, mix_co])
        db.flush()

        for co in (pw_co, mix_co):
            mo = MerchantOrder(
                consumer_order_id=co.id, store_id=fx["store_id"], store_name_snapshot="十三轮鲜果店",
                status="completed", subtotal_amount=Decimal("10.00"),
            )
            db.add(mo)
            db.flush()
            db.add(OrderItem(
                merchant_order_id=mo.id, product_id=fx["prod_id"], product_name_snapshot="十三轮预售鲜果",
                product_sku_snapshot=f"R13-P-{fx['suffix']}", unit_snapshot="盒", unit_price=Decimal("10.00"),
                quantity=1, shipped_quantity=1, line_total=Decimal("10.00"),
            ))
        db.flush()

        # Before enqueue: sync_view must already report not_applicable for pure wallet, and needs_review (NOT disabled!) for missing-tx cash order
        assert sync_view(db, pw_co)["status"] == "not_applicable"
        assert sync_view(db, mix_co)["status"] == "needs_review"

        # First dispatch enqueue on both orders (no pre-existing WechatShippingReport row)
        enqueue_shipping_report(db, pw_co)
        enqueue_shipping_report(db, mix_co)
        db.commit()

        assert db.get(WechatShippingReport, pw_co.id) is None
        rep = db.get(WechatShippingReport, mix_co.id)
        assert rep is not None
        assert rep.status == "needs_review"
        assert rep.last_code == "missing_wx_transaction_id"

        # Idempotent second call while still missing wx_transaction_id
        enqueue_shipping_report(db, mix_co)
        db.commit()
        db.refresh(rep)
        assert rep.status == "needs_review"
        assert rep.last_code == "missing_wx_transaction_id"

        # Backfill wx_transaction_id and re-enqueue -> transitions to queued and uploads ONCE
        mix_co.wx_transaction_id = f"wx-fixed-{fx['suffix']}"
        enqueue_shipping_report(db, mix_co)
        db.commit()
        db.refresh(rep)
        assert rep.status == "queued"
        assert rep.last_code is None
        mix_id = mix_co.id

    uploads: list[dict] = []

    class FakeGateway:
        def get_order(self, tx_id: str):
            return {
                "transaction_id": tx_id,
                "merchant_trade_no": mix_id.hex,
                "openid": f"wx-r13-b-{fx['suffix']}",
                "order_state": 1,
            }

        def upload(self, payload: dict):
            uploads.append(payload)

    res = report_wechat_shipping.run_once(limit=10, target_order_id=mix_id, gateway=FakeGateway())
    assert res == {"synced": 1}
    assert len(uploads) == 1

    # Re-calling enqueue after synced MUST NOT requeue or re-upload
    with SessionLocal() as db:
        mix_co = db.get(ConsumerOrder, mix_id)
        enqueue_shipping_report(db, mix_co)
        db.commit()
        rep = db.get(WechatShippingReport, mix_id)
        assert rep.status == "synced"
    res2 = report_wechat_shipping.run_once(limit=10, target_order_id=mix_id, gateway=FakeGateway())
    assert res2 == {}
    assert len(uploads) == 1


def test_r13_platform_pickup_filter_consistency_and_real_101_51_pagination():
    fx = _seed_r13_base()
    now = datetime.now(timezone.utc)
    base_time = now - timedelta(hours=10)

    with SessionLocal() as db:
        # 1 overdue-but-still-reserved row (expiry worker has NOT run yet)
        overdue_reserved = PickupReservation(
            user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
            product_name_snapshot="十三轮逾期未扫", unit_price_cents=1000, quantity=1, total_cents=1000,
            pickup_code=f"OV{fx['suffix'][:6].upper()}1", pickup_date=date.today(),
            expires_at=now - timedelta(hours=2), contact_name="逾期用户", contact_phone="13800138134",
            note="", status="reserved", stock_release_status="not_needed", created_at=base_time,
        )
        # 1 active (not yet expired) reserved row
        active_reserved = PickupReservation(
            user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
            product_name_snapshot="十三轮有效预约", unit_price_cents=1000, quantity=1, total_cents=1000,
            pickup_code=f"AC{fx['suffix'][:6].upper()}2", pickup_date=date.today(),
            expires_at=now + timedelta(hours=24), contact_name="有效用户", contact_phone="13800138135",
            note="", status="reserved", stock_release_status="not_needed", created_at=base_time + timedelta(seconds=1),
        )
        db.add_all([overdue_reserved, active_reserved])

        # Create 51 manual_review expired rows + 48 normal picked_up rows => 101 total for this store keyword
        kw = f"R13PAG-{fx['suffix']}"
        for i in range(51):
            db.add(PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
                product_name_snapshot=f"{kw}-MR-{i:03d}", unit_price_cents=1000, quantity=1, total_cents=1000,
                pickup_code=f"M{fx['suffix'][:4].upper()}{i:03d}", pickup_date=date.today(),
                expires_at=now - timedelta(hours=5), contact_name=f"核库{i}", contact_phone="13800138136",
                note="", status="expired", stock_release_status="manual_review",
                created_at=base_time + timedelta(seconds=10 + i),
            ))
        for i in range(50):
            db.add(PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
                product_name_snapshot=f"{kw}-OK-{i:03d}", unit_price_cents=1000, quantity=1, total_cents=1000,
                pickup_code=f"K{fx['suffix'][:4].upper()}{i:03d}", pickup_date=date.today(),
                expires_at=now + timedelta(hours=10), contact_name=f"已提{i}", contact_phone="13800138137",
                note="", status="picked_up", stock_release_status="not_needed",
                created_at=base_time + timedelta(seconds=100 + i),
            ))
        db.commit()
        overdue_code = overdue_reserved.pickup_code
        active_code = active_reserved.pickup_code

    client = TestClient(app)

    # Filter consistency: overdue reserved row MUST appear under status=expired and NEVER under status=reserved
    exp_resp = client.get(
        f"/api/v1/platform/pickup-reservations?status=expired&q={overdue_code}",
        headers=fx["admin_h"],
    )
    assert exp_resp.status_code == 200
    assert exp_resp.json()["total"] == 1
    assert exp_resp.json()["items"][0]["pickup_code"] == overdue_code
    assert exp_resp.json()["items"][0]["status"] == "expired"

    res_overdue = client.get(
        f"/api/v1/platform/pickup-reservations?status=reserved&q={overdue_code}",
        headers=fx["admin_h"],
    )
    assert res_overdue.status_code == 200
    assert res_overdue.json()["total"] == 0
    assert res_overdue.json()["items"] == []

    res_active = client.get(
        f"/api/v1/platform/pickup-reservations?status=reserved&q={active_code}",
        headers=fx["admin_h"],
    )
    assert res_active.status_code == 200
    assert res_active.json()["total"] == 1
    assert res_active.json()["items"][0]["status"] == "reserved"

    # Real 101-row pagination across offset=0, 50, 100
    p1 = client.get(f"/api/v1/platform/pickup-reservations?q={kw}&limit=50&offset=0", headers=fx["admin_h"]).json()
    p2 = client.get(f"/api/v1/platform/pickup-reservations?q={kw}&limit=50&offset=50", headers=fx["admin_h"]).json()
    p3 = client.get(f"/api/v1/platform/pickup-reservations?q={kw}&limit=50&offset=100", headers=fx["admin_h"]).json()
    assert p1["total"] == 101 and len(p1["items"]) == 50
    assert p2["total"] == 101 and len(p2["items"]) == 50
    assert p3["total"] == 101 and len(p3["items"]) == 1

    # Real 51-row manual_review pagination -> resolve 51st item on page 2 -> page 2 becomes empty with total=50
    mr_p2 = client.get(
        f"/api/v1/platform/pickup-reservations?stock_release_status=manual_review&q={kw}&limit=50&offset=50",
        headers=fx["admin_h"],
    ).json()
    assert mr_p2["total"] == 51 and len(mr_p2["items"]) == 1
    last_id = mr_p2["items"][0]["id"]

    resolve_resp = client.post(
        f"/api/v1/platform/pickup-reservations/{last_id}/resolve-stock-review",
        headers=fx["admin_h"],
        json={"note": "末页核库完成"},
    )
    assert resolve_resp.status_code == 200

    mr_p2_after = client.get(
        f"/api/v1/platform/pickup-reservations?stock_release_status=manual_review&q={kw}&limit=50&offset=50",
        headers=fx["admin_h"],
    ).json()
    assert mr_p2_after["total"] == 50 and len(mr_p2_after["items"]) == 0
    mr_p1_fallback = client.get(
        f"/api/v1/platform/pickup-reservations?stock_release_status=manual_review&q={kw}&limit=50&offset=0",
        headers=fx["admin_h"],
    ).json()
    assert mr_p1_fallback["total"] == 50 and len(mr_p1_fallback["items"]) == 50


def test_r13_consumer_lookup_reservation_by_client_request_id_past_30_newer_rows():
    fx = _seed_r13_base()
    now = datetime.now(timezone.utc)
    target_req_id = uuid.uuid4()
    with SessionLocal() as db:
        db.add(PickupReservation(
            user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
            product_name_snapshot="十三轮最早请求", unit_price_cents=1000, quantity=1, total_cents=1000,
            pickup_code=f"RQ{fx['suffix'][:6].upper()}0", pickup_date=date.today(),
            expires_at=now + timedelta(hours=24), client_request_id=target_req_id,
            contact_name="张三", contact_phone="13800138138", note="", status="reserved",
            stock_release_status="not_needed", created_at=now - timedelta(hours=5),
        ))
        for i in range(32):
            db.add(PickupReservation(
                user_id=fx["buyer_id"], pickup_point_id=fx["point_id"], product_id=fx["prod_id"],
                product_name_snapshot=f"新预约-{i}", unit_price_cents=1000, quantity=1, total_cents=1000,
                pickup_code=f"N{fx['suffix'][:4].upper()}{i:03d}", pickup_date=date.today(),
                expires_at=now + timedelta(hours=24), contact_name="张三", contact_phone="13800138138",
                note="", status="reserved", stock_release_status="not_needed",
                created_at=now - timedelta(minutes=40 - i),
            ))
        db.commit()

    client = TestClient(app)
    default_list = client.get("/api/v1/consumer/pickup-reservations", headers=fx["buyer_h"]).json()["items"]
    assert len(default_list) == 30
    assert all(item.get("client_request_id") != str(target_req_id) for item in default_list)

    exact = client.get(
        f"/api/v1/consumer/pickup-reservations?client_request_id={target_req_id}",
        headers=fx["buyer_h"],
    ).json()["items"]
    assert len(exact) == 1
    assert exact[0]["client_request_id"] == str(target_req_id)


def test_r13_readonly_legacy_refund_audit_script_flags_unsplit_wallet_refund():
    fx = _seed_r13_base()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        co = ConsumerOrder(
            user_id=fx["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=f"r13-rf-{fx['suffix']}",
            status="paid", fulfillment_mode="delivery", total_amount=Decimal("100.00"),
            wallet_applied_cents=4000, wallet_principal_cents=3000, wallet_bonus_cents=1000,
            wx_transaction_id=f"wx-r13-{fx['suffix']}", expires_at=now + timedelta(minutes=30), paid_at=now,
            recipient_name="退款审计", recipient_phone="13800138139",
            province="四川省", city="宜宾市", district="翠屏区", address_detail="翠屏路13号",
        )
        db.add(co)
        db.flush()
        mo = MerchantOrder(
            consumer_order_id=co.id, store_id=fx["store_id"], store_name_snapshot="十三轮鲜果店",
            status="completed", subtotal_amount=Decimal("100.00"),
        )
        db.add(mo)
        db.flush()
        asr = AfterSaleRequest(
            merchant_order_id=mo.id, consumer_user_id=fx["buyer_id"], kind="refund_only",
            status="approved_pending_refund", reason="测试对账", requested_amount=Decimal("100.00"),
        )
        db.add(asr)
        db.flush()
        rec = RefundRecord(
            after_sale_request_id=asr.id, consumer_order_id=co.id,
            out_refund_no=f"r13ref{fx['suffix']}", original_transaction_id=co.wx_transaction_id,
            total_cents=10000, refund_cents=6000, wechat_refund_cents=6000, wallet_refund_cents=4000,
            wallet_principal_refund_cents=0, wallet_bonus_refund_cents=0,
            state="succeeded", verified_at=now,
        )
        db.add(rec)
        db.commit()
        rec_id = str(rec.id)

    report = collect_legacy_refund_audit()
    matched = [row for row in report["discrepancies"] if row["refund_record_id"] == rec_id]
    assert len(matched) == 1
    assert any("wallet_split_mismatch" in issue for issue in matched[0]["issues"])
