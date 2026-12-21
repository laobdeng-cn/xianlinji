"""Round 7 regression suite: closing NEW-P2-01 through NEW-P2-05.

Covers:
- NEW-P2-01: Checkout page uses consistent 2-decimal money strings (no bare ¥0).
- NEW-P2-02: InvitePosterModal exposes explicit retry button when wxacode falls back to code_card.
- NEW-P2-03: Channel-accurate after-sale refund notices for pure WeChat, pure Wallet, and Mixed orders.
- NEW-P2-04: Verifier overview capabilities & hidden after-sale/shipping tiles & tabs.
- NEW-P2-05: Merchant orders tab switching & pagination guard against stale async responses.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import re
import uuid

from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.merchant import Merchant, MerchantStaffBinding
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.services.checkout import snapshots
from app.services.order_followup import after_sale_snapshot

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_new_p2_03_channel_accurate_after_sale_refund_notices():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"r7-own-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="七轮店主", is_active=True)
        buyer = User(wechat_openid=f"wx-r7-b-{suffix}", nickname="七轮买家", is_active=True)
        db.add_all([owner, buyer])
        db.flush()
        merchant = Merchant(owner_user_id=owner.id, business_name=f"七轮农场-{suffix}", status="approved", qualification_status="approved")
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"七轮直营店-{suffix}", slug=f"r7-{suffix}", status="active")
        db.add(store)
        db.flush()

        def _make_order_and_case(tag: str, wallet_cents: int, wx_tx: str | None, rec_wx: int | None, rec_wal: int | None):
            parent = ConsumerOrder(
                user_id=buyer.id,
                client_request_id=uuid.uuid4(),
                request_fingerprint=f"r7-{tag}-{suffix}",
                status="paid",
                fulfillment_mode="delivery",
                total_amount=Decimal("100.00"),
                wallet_applied_cents=wallet_cents,
                wallet_principal_cents=wallet_cents,
                wallet_bonus_cents=0,
                wx_transaction_id=wx_tx,
                expires_at=now + timedelta(minutes=30),
                paid_at=now,
                recipient_name="收货人",
                recipient_phone="13800138777",
                province="四川省",
                city="宜宾市",
                district="翠屏区",
                address_detail="翠屏路7号",
            )
            db.add(parent)
            db.flush()
            child = MerchantOrder(
                consumer_order_id=parent.id,
                store_id=store.id,
                store_name_snapshot=store.name,
                status="awaiting_fulfillment",
                subtotal_amount=Decimal("100.00"),
                delivery_fee=Decimal("0.00"),
            )
            db.add(child)
            db.flush()
            req = AfterSaleRequest(
                merchant_order_id=child.id,
                consumer_user_id=buyer.id,
                kind="refund_only",
                status="requested",
                reason=f"测试-{tag}",
                requested_amount=Decimal("100.00"),
            )
            db.add(req)
            db.flush()
            if rec_wx is not None and rec_wal is not None:
                db.add(RefundRecord(
                    after_sale_request_id=req.id,
                    consumer_order_id=parent.id,
                    out_refund_no=f"RF-{tag}-{suffix}",
                    original_transaction_id=wx_tx or f"WALLET-{parent.id.hex[:20]}",
                    refund_cents=rec_wx if rec_wx > 0 else rec_wal,
                    wechat_refund_cents=rec_wx,
                    wallet_refund_cents=rec_wal,
                    wallet_principal_refund_cents=rec_wal,
                    wallet_bonus_refund_cents=0,
                    total_cents=10000,
                    state="succeeded",
                    verified_at=now,
                ))
            return parent, req

        wx_parent, wx_req = _make_order_and_case("wx", 0, f"WX-{suffix}", None, None)
        wal_parent, wal_req = _make_order_and_case("wal", 10000, None, None, None)
        wal_rec_parent, wal_rec_req = _make_order_and_case("walrec", 10000, None, 0, 10000)
        mix_parent, mix_req = _make_order_and_case("mix", 4000, f"WXMIX-{suffix}", 6000, 4000)
        db.commit()

        # Check both serialize_orders (checkout.py) and after_sale_snapshot (order_followup.py)
        serialized = snapshots(db, [wx_parent, wal_parent, wal_rec_parent, mix_parent])
        notices_by_fp = {
            o["stores"][0]["after_sales"][0]["reason"]: o["stores"][0]["after_sales"][0]["notice"]
            for o in serialized
        }

        assert "仅微信支付已验证的退款 SUCCESS" in notices_by_fp["测试-wx"]
        assert "纯储值" in notices_by_fp["测试-wal"] and "仅微信支付" not in notices_by_fp["测试-wal"]
        assert "纯储值" in notices_by_fp["测试-walrec"] and "仅微信支付" not in notices_by_fp["测试-walrec"]
        assert "混合支付" in notices_by_fp["测试-mix"] and "储值" in notices_by_fp["测试-mix"] and "微信" in notices_by_fp["测试-mix"]

        snap_wx = after_sale_snapshot(db, db.get(AfterSaleRequest, wx_req.id))
        snap_wal = after_sale_snapshot(db, db.get(AfterSaleRequest, wal_rec_req.id))
        snap_mix = after_sale_snapshot(db, db.get(AfterSaleRequest, mix_req.id))
        assert snap_wx["notice"] == notices_by_fp["测试-wx"]
        assert snap_wal["notice"] == notices_by_fp["测试-walrec"]
        assert snap_mix["notice"] == notices_by_fp["测试-mix"]


def test_new_p2_04_verifier_overview_capabilities_hide_after_sale_and_shipping():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        owner = User(email=f"r7-own2-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="七轮店主2", is_active=True)
        verifier = User(email=f"r7-ver-{suffix}@example.test", password_hash=hash_password("Pass1234!"), nickname="七轮核销员", is_active=True)
        db.add_all([owner, verifier])
        db.flush()
        merchant = Merchant(owner_user_id=owner.id, business_name=f"七轮核销店-{suffix}", status="approved", qualification_status="approved")
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"七轮核销门店-{suffix}", slug=f"r7v-{suffix}", status="active")
        db.add(store)
        db.add(MerchantStaffBinding(merchant_id=merchant.id, user_id=verifier.id, role="verifier", label="核销员", is_active=True))
        db.commit()
        owner_h = {"Authorization": f"Bearer {create_access_token(owner.id, merchant.id)[0]}"}
        ver_h = {"Authorization": f"Bearer {create_access_token(verifier.id, merchant.id)[0]}"}

    client = TestClient(app)
    r_ver = client.get("/api/v1/merchant/mobile/overview", headers=ver_h)
    assert r_ver.status_code == 200, r_ver.text
    dv = r_ver.json()
    assert dv["capabilities"]["verify_pickup"] is True
    assert dv["capabilities"]["review_after_sales"] is False
    assert dv["capabilities"]["ship_orders"] is False
    assert dv["kpis"]["after_sale_requested"] == 0
    assert dv["kpis"]["ready_to_ship"] == 0

    r_own = client.get("/api/v1/merchant/mobile/overview", headers=owner_h)
    assert r_own.status_code == 200, r_own.text
    do = r_own.json()
    assert do["capabilities"]["review_after_sales"] is True
    assert do["capabilities"]["ship_orders"] is True


def test_new_p2_01_02_04_05_frontend_guards():
    checkout_src = (REPO_ROOT / "apps/miniapp/src/pages/checkout/index.vue").read_text(encoding="utf-8")
    assert re.search(r"¥0([^.0-9]|$)", checkout_src) is None, "Found unformatted ¥0 in checkout/index.vue"
    assert "自提免运费 ¥0.00" in checkout_src
    assert "满额包邮 ¥0.00" in checkout_src

    poster_src = (REPO_ROOT / "apps/miniapp/src/components/InvitePosterModal.vue").read_text(encoding="utf-8")
    assert "codeVisualMode === 'code_card'" in poster_src
    assert "重新获取小程序码" in poster_src

    m_idx_src = (REPO_ROOT / "apps/miniapp/src/pages/merchant/index.vue").read_text(encoding="utf-8")
    assert 'v-if="canReviewAfterSales"' in m_idx_src
    assert 'v-if="canShipOrders"' in m_idx_src

    m_ord_src = (REPO_ROOT / "apps/miniapp/src/pages/merchant/orders.vue").read_text(encoding="utf-8")
    assert "loadRequestSeq" in m_ord_src
    assert "loadMoreRequestSeq" in m_ord_src
    assert "seq !== loadRequestSeq" in m_ord_src
