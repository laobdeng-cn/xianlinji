"""End-to-end PostgreSQL tests for P1 backend business closure (migrations 0055-0058)."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1.routes import payments, qualification
from app.core.consumer_auth import create_consumer_token
from app.core.security import create_access_token, create_platform_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.after_sales import AfterSaleRequest
from app.models.category import Category
from app.models.consumer_address import ConsumerAddress
from app.models.consumer_message import WechatSubscribeAuthorization, WechatSubscribeDelivery
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.services import carrier_tracking, wechat_subscribe
from app.services.consumer_inbox import order_message, sale_message
from app.services.consumer_security import record_issued_session

pytestmark = pytest.mark.skipif(os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1", reason="Disposable PostgreSQL required")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_commerce_fixture(db):
    suffix = uuid.uuid4().hex[:8]
    admin = User(is_platform_admin=True)
    owner = User(email=f"m-{suffix}@example.com", password_hash="x")
    buyer = User(wechat_openid=f"wx-buyer-{suffix}", nickname="测试买家")
    db.add_all([admin, owner, buyer])
    db.flush()

    merchant = Merchant(
        owner_user_id=owner.id, business_name=f"鲜邻农场-{suffix}",
        status="approved", qualification_status="approved",
    )
    db.add(merchant)
    db.flush()

    store_a = Store(merchant_id=merchant.id, name=f"青禾农场-{suffix}", slug=f"farm-a-{suffix}", status="active")
    store_b = Store(merchant_id=merchant.id, name=f"田园果社-{suffix}", slug=f"farm-b-{suffix}", status="active")
    cat_fresh = Category(name=f"生鲜蔬果-{suffix}", slug=f"fresh-{suffix}")
    cat_grain = Category(name=f"粮油副食-{suffix}", slug=f"grain-{suffix}")
    db.add_all([store_a, store_b, cat_fresh, cat_grain])
    db.flush()

    prod_a = Product(
        store_id=store_a.id, category_id=cat_fresh.id, name="有机番茄",
        sku=f"SKU-A-{suffix}", price=Decimal("50.00"), unit="箱",
        stock_quantity=20, status="on_sale", review_status="approved",
    )
    prod_b = Product(
        store_id=store_b.id, category_id=cat_grain.id, name="五常大米",
        sku=f"SKU-B-{suffix}", price=Decimal("100.00"), unit="袋",
        stock_quantity=20, status="on_sale", review_status="approved",
    )
    address = ConsumerAddress(
        user_id=buyer.id, recipient_name="测试收货人", recipient_phone="13800138000",
        province="广东省", city="深圳市", district="南山区", detail="科技园测试路 1 号", is_default=True,
    )
    db.add_all([prod_a, prod_b, address])
    db.flush()

    tokens = {
        "admin": create_platform_access_token(admin.id)[0],
        "merchant": create_access_token(owner.id, merchant.id)[0],
        "buyer": create_consumer_token(buyer.id)[0],
    }
    ids = {
        "admin_id": admin.id, "owner_id": owner.id, "buyer_id": buyer.id,
        "merchant_id": merchant.id, "store_a_id": store_a.id, "store_b_id": store_b.id,
        "cat_fresh_id": cat_fresh.id, "cat_grain_id": cat_grain.id,
        "prod_a_id": prod_a.id, "prod_b_id": prod_b.id, "address_id": address.id,
    }
    db.commit()
    return ids, tokens


def test_new_user_coupon_reservation_payment_and_release(monkeypatch):
    with SessionLocal() as db:
        ids, tokens = _seed_commerce_fixture(db)
    client = TestClient(app)
    buyer = _headers(tokens["buyer"])
    now = datetime.now(timezone.utc)
    terms = dict(
        title="新人优惠", minimum_cents=5000, discount_cents=1000, quantity_limit=10,
        starts_at=(now - timedelta(hours=1)).isoformat(), ends_at=(now + timedelta(days=1)).isoformat(),
    )
    merchant_terms = dict(terms, request_id=str(uuid.uuid4()), store_id=str(ids["store_a_id"]))
    for invalid in ({"discount_cents": 5000}, {"ends_at": terms["starts_at"]}, {"discount_bps": 8000}):
        result = client.post("/api/v1/merchant/coupon-campaigns", headers=_headers(tokens["merchant"]),
                             json={**merchant_terms, **invalid})
        assert result.status_code == 422, result.text

    orders = "/api/v1/consumer/orders"
    base = dict(address_id=str(ids["address_id"]), items=[dict(product_id=str(ids["prod_a_id"]), quantity=1)])
    requests = []
    for rule in ({"coupon_kind": "new"}, {"new_user_only": True}):
        campaign = client.post("/api/v1/platform/coupon-campaigns", headers=_headers(tokens["admin"]),
                               json=dict(terms, request_id=str(uuid.uuid4()), **rule))
        assert campaign.status_code == 201, campaign.text
        claimed = client.post(f"/api/v1/coupon-campaigns/{campaign.json()['id']}/claim", headers=buyer)
        body = dict(base, coupon_id=claimed.json()["id"])
        quote = client.post("/api/v1/consumer/checkout/quote", json=body, headers=buyer)
        requests.append(dict(body, client_request_id=str(uuid.uuid4()), quote_token=quote.json()["quote_token"]))

    def place(body):
        return client.post(orders, headers=buyer, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(place, requests))
    codes = [res.status_code for res in results]
    assert sorted(codes) == [201, 409], [res.text for res in results]
    won, lost = codes.index(201), codes.index(409)
    assert results[lost].json()["checkout"]["code"] == "coupon_new_user_held"
    first = results[won].json()["id"]
    assert place(requests[won]).json()["id"] == first
    assert client.post(f"{orders}/{first}/cancel", headers=buyer).status_code == 200
    retry = place(requests[lost])
    assert retry.status_code == 201, retry.text
    discounted = retry.json()["id"]
    ordinary = place(dict(base, client_request_id=str(uuid.uuid4()))).json()["id"]
    monkeypatch.setattr(payments, "WechatPay", lambda: object())
    with SessionLocal() as db, db.begin():
        db.get(ConsumerOrder, uuid.UUID(ordinary)).payment_initiated_at = now
    prepay = f"{orders}/{discounted}/wechat-prepay"
    blocked = client.post(prepay, headers=buyer)
    assert blocked.status_code == 409 and blocked.json()["checkout"]["code"] == "first_payment_pending"
    with SessionLocal() as db, db.begin():
        db.get(ConsumerOrder, uuid.UUID(ordinary)).status = "paid"
    blocked = client.post(prepay, headers=buyer)
    assert blocked.status_code == 409 and blocked.json()["checkout"]["code"] == "coupon_new_user_only"


def test_extended_coupons_discount_store_category_and_new_user():
    with SessionLocal() as db:
        ids, tokens = _seed_commerce_fixture(db)
    client = TestClient(app)
    now = datetime.now(timezone.utc)
    starts = (now - timedelta(minutes=5)).isoformat()
    ends = (now + timedelta(days=5)).isoformat()

    # 1. Platform percentage discount coupon (85折, cap 10元) scoped to fresh category
    disc_res = client.post(
        "/api/v1/platform/coupon-campaigns",
        headers=_headers(tokens["admin"]),
        json={
            "request_id": str(uuid.uuid4()),
            "title": "生鲜8.5折券",
            "coupon_kind": "discount",
            "scope_type": "category",
            "category_id": str(ids["cat_fresh_id"]),
            "minimum_cents": 5000,
            "discount_cents": 0,
            "discount_bps": 8500,
            "max_discount_cents": 1000,
            "quantity_limit": 10,
            "starts_at": starts,
            "ends_at": ends,
        },
    )
    assert disc_res.status_code == 201, disc_res.text
    disc_campaign = disc_res.json()
    assert disc_campaign["coupon_kind"] == "discount"
    assert disc_campaign["discount_bps"] == 8500
    assert disc_campaign["category_name"] is not None

    disc_claim = client.post(
        f"/api/v1/coupon-campaigns/{disc_campaign['id']}/claim",
        headers=_headers(tokens["buyer"]),
    )
    assert disc_claim.status_code == 201, disc_claim.text
    disc_claim_id = disc_claim.json()["id"]

    # Buying 2x prod_a (100元 fresh) + 1x prod_b (100元 grain): 15% of 100元 = 15元 -> capped at 10元 (1000 cents)!
    quote = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=_headers(tokens["buyer"]),
        json={
            "address_id": str(ids["address_id"]),
            "items": [
                {"product_id": str(ids["prod_a_id"]), "quantity": 2},
                {"product_id": str(ids["prod_b_id"]), "quantity": 1},
            ],
            "coupon_id": disc_claim_id,
        },
    )
    assert quote.status_code == 200, quote.text
    qdata = quote.json()
    assert qdata["coupon_discount"] == 1000
    assert Decimal(qdata["total_amount"]) == Decimal("190.00")

    # Wrong category only -> rejected
    bad_scope = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=_headers(tokens["buyer"]),
        json={
            "address_id": str(ids["address_id"]),
            "items": [{"product_id": str(ids["prod_b_id"]), "quantity": 1}],
            "coupon_id": disc_claim_id,
        },
    )
    assert bad_scope.status_code == 409

    # 2. Merchant shop coupon scoped to store_a
    shop_res = client.post(
        "/api/v1/merchant/coupon-campaigns",
        headers=_headers(tokens["merchant"]),
        json={
            "request_id": str(uuid.uuid4()),
            "store_id": str(ids["store_a_id"]),
            "title": "青禾店铺满50减8",
            "minimum_cents": 5000,
            "discount_cents": 800,
            "quantity_limit": 20,
            "starts_at": starts,
            "ends_at": ends,
        },
    )
    assert shop_res.status_code == 201, shop_res.text
    shop_campaign = shop_res.json()
    assert shop_campaign["coupon_kind"] == "shop" and shop_campaign["scope_type"] == "store"
    assert client.get("/api/v1/merchant/coupon-campaigns", headers=_headers(tokens["merchant"])).json()["items"]

    shop_claim = client.post(
        f"/api/v1/coupon-campaigns/{shop_campaign['id']}/claim",
        headers=_headers(tokens["buyer"]),
    ).json()["id"]
    shop_quote = client.post(
        "/api/v1/consumer/checkout/quote",
        headers=_headers(tokens["buyer"]),
        json={
            "address_id": str(ids["address_id"]),
            "items": [{"product_id": str(ids["prod_a_id"]), "quantity": 1}],
            "coupon_id": shop_claim,
        },
    )
    assert shop_quote.status_code == 200 and shop_quote.json()["coupon_discount"] == 800

    # 3. New-user coupon blocked once user has a paid order
    new_res = client.post(
        "/api/v1/platform/coupon-campaigns",
        headers=_headers(tokens["admin"]),
        json={
            "request_id": str(uuid.uuid4()),
            "title": "新人首单减10",
            "coupon_kind": "new",
            "minimum_cents": 5000,
            "discount_cents": 1000,
            "quantity_limit": 5,
            "starts_at": starts,
            "ends_at": ends,
        },
    )
    assert new_res.status_code == 201 and new_res.json()["new_user_only"] is True
    new_camp_id = new_res.json()["id"]
    with SessionLocal() as db:
        paid_order = ConsumerOrder(
            user_id=ids["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
            total_amount=Decimal("50.00"), status="paid", expires_at=now + timedelta(hours=1),
            recipient_name="测试", recipient_phone="13800138000", province="广东省", city="深圳市", district="南山区",
            address_detail="测试地址",
        )
        db.add(paid_order)
        db.commit()
    blocked_claim = client.post(
        f"/api/v1/coupon-campaigns/{new_camp_id}/claim",
        headers=_headers(tokens["buyer"]),
    )
    assert blocked_claim.status_code == 409


def test_return_carrier_tracking_refresh_and_fallback(monkeypatch):
    with SessionLocal() as db:
        ids, tokens = _seed_commerce_fixture(db)
        now = datetime.now(timezone.utc)
        order = ConsumerOrder(
            user_id=ids["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
            total_amount=Decimal("50.00"), status="paid", expires_at=now + timedelta(hours=1),
            recipient_name="测试", recipient_phone="13800138000", province="广东省", city="深圳市", district="南山区",
            address_detail="测试地址",
        )
        db.add(order)
        db.flush()
        child = MerchantOrder(
            consumer_order_id=order.id, store_id=ids["store_a_id"], store_name_snapshot="青禾农场",
            subtotal_amount=Decimal("50.00"), delivery_fee=Decimal("0.00"), status="shipped",
        )
        db.add(child)
        db.flush()
        ticket = AfterSaleRequest(
            merchant_order_id=child.id, consumer_user_id=ids["buyer_id"],
            requested_amount=Decimal("50.00"), reason="水果运输途中压坏申请退货退款",
            kind="return_refund", status="return_in_transit",
            return_address={"recipient": "仓管", "phone": "13800001111", "detail": "深圳南山仓 1 号"},
            return_carrier="SF", return_tracking_number="SF1234567890",
        )
        db.add(ticket)
        db.commit()
        child_id, ticket_id = child.id, ticket.id

    client = TestClient(app)
    # Without configured adapter -> manual fallback
    monkeypatch.setattr(carrier_tracking, "carrier_adapter", lambda: None)
    r0 = client.post(
        f"/api/v1/consumer/merchant-orders/{child_id}/after-sale/{ticket_id}/return-tracking/refresh",
        headers=_headers(tokens["buyer"]),
    )
    assert r0.status_code == 200 and r0.json()["refresh"] == "manual"

    # With mocked adapter -> inserts deduplicated carrier events and throttles subsequent refresh
    monkeypatch.setattr(carrier_tracking, "carrier_adapter", lambda: ("https://carrier.example/track", "tok"))
    monkeypatch.setattr(
        carrier_tracking,
        "read_carrier",
        lambda adapter, carrier, number: carrier_tracking.CarrierReply(
            carrier=carrier,
            tracking_number=number,
            events=[
                carrier_tracking.CarrierUpdate(
                    id="evt-1", type="picked_up", description="顺丰已揽收退回包裹",
                    occurred_at=datetime.now(timezone.utc) - timedelta(minutes=10),
                ),
                carrier_tracking.CarrierUpdate(
                    id="evt-2", type="in_transit", description="快件已发往深圳分拨中心",
                    occurred_at=datetime.now(timezone.utc) - timedelta(minutes=2),
                ),
            ],
        ),
    )
    r1 = client.post(
        f"/api/v1/consumer/merchant-orders/{child_id}/after-sale/{ticket_id}/return-tracking/refresh",
        headers=_headers(tokens["buyer"]),
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["refresh"] == "updated"
    assert len(r1.json()["items"]) == 2
    assert r1.json()["tracking_type"] == "carrier_verified"

    detail = client.get(f"/api/v1/consumer/orders/{order.id}", headers=_headers(tokens["buyer"]))
    assert detail.status_code == 200, detail.text
    events = detail.json()["stores"][0]["after_sale"]["return_tracking"]
    assert len(events) == 2
    assert {event["event_type"] for event in events} == {"picked_up", "in_transit"}

    # Second call within 5 minutes is throttled
    r2 = client.post(
        f"/api/v1/merchant/after-sales/{ticket_id}/return-tracking/refresh",
        headers=_headers(tokens["merchant"]),
    )
    assert r2.status_code == 200 and r2.json()["refresh"] == "recent"
    assert len(r2.json()["items"]) == 2


def test_consumer_security_sessions_audit_and_feedback():
    with SessionLocal() as db:
        ids, tokens = _seed_commerce_fixture(db)
        buyer = db.get(User, ids["buyer_id"])
        tok1, _ = create_consumer_token(buyer.id, buyer.consumer_session_version)
        tok2, _ = create_consumer_token(buyer.id, buyer.consumer_session_version)
        s1 = record_issued_session(db, buyer, tok1, "wechat", event_type="login_wechat", event_detail="设备 A 登录")
        s2 = record_issued_session(db, buyer, tok2, "phone", event_type="login_phone", event_detail="设备 B 登录")
        db.commit()
        tid1, tid2 = str(s1.token_id), str(s2.token_id)

    client = TestClient(app)
    sessions = client.get("/api/v1/consumer/security/sessions", headers=_headers(tok1))
    assert sessions.status_code == 200, sessions.text
    assert len(sessions.json()["items"]) >= 2

    # Revoke device B from device A -> device B token immediately rejected
    del_res = client.delete(f"/api/v1/consumer/security/sessions/{tid2}", headers=_headers(tok1))
    assert del_res.status_code == 204
    assert client.get("/api/v1/consumer/me", headers=_headers(tok2)).status_code == 401

    # Revoke others rotates session_version and issues fresh token
    rot = client.post("/api/v1/consumer/security/sessions/revoke-others", headers=_headers(tok1))
    assert rot.status_code == 200, rot.text
    fresh = rot.json()["access_token"]
    assert client.get("/api/v1/consumer/me", headers=_headers(tok1)).status_code == 401
    assert client.get("/api/v1/consumer/me", headers=_headers(fresh)).status_code == 200

    events = client.get("/api/v1/consumer/security/events", headers=_headers(fresh))
    assert events.status_code == 200
    types = {item["event_type"] for item in events.json()["items"]}
    assert {"login_wechat", "login_phone", "session_revoked", "revoke_other_sessions"}.issubset(types)

    # Feedback submit + platform reply + inbox message
    fb = client.post(
        "/api/v1/consumer/feedback",
        headers=_headers(fresh),
        json={"category": "suggestion", "content": "希望能增加晚间冷链配送时段", "contact": "13800138000"},
    )
    assert fb.status_code == 201, fb.text
    ticket_id = fb.json()["id"]
    assert len(client.get("/api/v1/consumer/feedback", headers=_headers(fresh)).json()["items"]) == 1

    reply = client.post(
        f"/api/v1/platform/feedback/{ticket_id}/reply",
        headers=_headers(tokens["admin"]),
        json={"reply": "已记录您的冷链配送建议，本月将在南山区试点晚间配送。"},
    )
    assert reply.status_code == 200 and reply.json()["status"] == "replied"
    inbox = client.get("/api/v1/consumer/inbox", headers=_headers(fresh)).json()["items"]
    assert any(item["title"] == "您的反馈已回复" for item in inbox)


def test_wechat_subscribe_messages_and_onboarding_store_provisioning(monkeypatch, tmp_path):
    with SessionLocal() as db:
        ids, tokens = _seed_commerce_fixture(db)
        now = datetime.now(timezone.utc)
        order = ConsumerOrder(
            user_id=ids["buyer_id"], client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
            total_amount=Decimal("50.00"), status="paid", expires_at=now + timedelta(hours=1),
            recipient_name="测试", recipient_phone="13800138000", province="广东省", city="深圳市", district="南山区",
            address_detail="测试地址",
        )
        db.add(order)
        db.commit()
        order_id = order.id

    client = TestClient(app)
    # 1. Subscribe grants + enqueue on shipment + fail-closed dispatch
    grant = client.post(
        "/api/v1/consumer/inbox/subscribe-auth",
        headers=_headers(tokens["buyer"]),
        json={"grants": [{"scene": "order_shipped", "template_id": "TPL_ORDER_SHIP_001", "accepted": True}] * 2},
    )
    assert grant.status_code == 200 and grant.json()["items"][0]["remaining_count"] == 1

    with SessionLocal() as db:
        order = db.get(ConsumerOrder, order_id)
        order_message(db, order, f"shipped:{uuid.uuid4()}", "订单已发货", "青禾农场已发货，请注意查收。")
        assert not wechat_subscribe.enqueue_subscribe_delivery(
            db, user_id=ids["buyer_id"], scene="order_shipped", event_key=str(uuid.uuid4()),
            page="/pages/orders/index", data={},
        )
        db.commit()
        auth_row = db.scalar(select(WechatSubscribeAuthorization).where(
            WechatSubscribeAuthorization.user_id == ids["buyer_id"],
            WechatSubscribeAuthorization.scene == "order_shipped",
        ))
        assert auth_row.remaining_count == 0
        delivery = db.scalar(select(WechatSubscribeDelivery).where(WechatSubscribeDelivery.user_id == ids["buyer_id"]))
        assert delivery is not None and delivery.status == "queued"

    # Without WeChat credentials configured -> fail-closed skipped_unconfigured
    unconfigured = wechat_subscribe.get_settings().model_copy(update={"wechat_appid": None, "wechat_appsecret": None})
    monkeypatch.setattr(wechat_subscribe, "get_settings", lambda: unconfigured)
    disp = client.post("/api/v1/platform/inbox/subscribe-dispatch", headers=_headers(tokens["admin"]))
    assert disp.status_code == 200 and disp.json()["skipped_unconfigured"] >= 1

    # 1b. Mark all unread inbox messages read (category-filtered and full)
    read_order = client.put("/api/v1/consumer/inbox/read-all?category=order", headers=_headers(tokens["buyer"]))
    assert read_order.status_code == 200
    assert read_order.json()["marked"] >= 1
    assert read_order.json()["unread"]["order"] == 0
    read_again = client.put("/api/v1/consumer/inbox/read-all", headers=_headers(tokens["buyer"]))
    assert read_again.status_code == 200 and sum(read_again.json()["unread"].values()) == 0

    # 2. Onboarding approval auto-creates draft Store and platform activate enables merchant
    settings = qualification.get_settings().model_copy(update={"consumer_onboarding_enabled": True})
    monkeypatch.setattr(qualification, "get_settings", lambda: settings)
    monkeypatch.setattr(qualification, "EVIDENCE_DIR", tmp_path / "evidence")
    with SessionLocal() as db:
        applicant = User(wechat_openid=f"wx-app-{uuid.uuid4()}")
        db.add(applicant)
        db.flush()
        app_token, _ = create_consumer_token(applicant.id)
        db.commit()
    app_headers = _headers(app_token)
    created = client.post(
        "/api/v1/consumer/merchant-onboarding",
        headers=app_headers,
        json={
            "entity_type": "farmer", "legal_name": "春晖生态农场",
            "contact_name": "李农", "contact_phone": "13900139000", "business_address": "惠州市博罗县生态路 8 号",
        },
    )
    assert created.status_code == 201, created.text
    app_id = created.json()["id"]
    merchant_id = created.json()["merchant_id"]
    pdf = b"%PDF-1.4\n" + b"synthetic evidence payload\n" * 2
    for doc_type in ("identity_proof", "agriculture_proof"):
        up = client.post(
            f"/api/v1/consumer/merchant-onboarding/{app_id}/documents",
            headers=app_headers, data={"document_type": doc_type},
            files={"file": ("doc.pdf", pdf, "application/pdf")},
        )
        assert up.status_code == 201
    assert client.post(f"/api/v1/consumer/merchant-onboarding/{app_id}/submit", headers=app_headers).status_code == 200
    assert client.post(
        f"/api/v1/platform/verifications/{app_id}/review",
        headers=_headers(tokens["admin"]),
        json={"decision": "approved"},
    ).status_code == 200

    state = client.get("/api/v1/consumer/merchant-onboarding", headers=app_headers).json()
    assert state["merchant_status"] == "pending"
    assert state["store_id"] is not None and state["store_status"] == "draft"

    activated = client.post(
        f"/api/v1/platform/merchants/{merchant_id}/activate?activate_store=true",
        headers=_headers(tokens["admin"]),
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["merchant_status"] == "approved"
    assert activated.json()["store_status"] == "active"
