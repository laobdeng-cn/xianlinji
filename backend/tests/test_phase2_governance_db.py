"""PostgreSQL tests for Phase 2 performance (batch snapshots) and operational governance."""

import copy
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event, select

from app.core.consumer_auth import create_consumer_token
from app.db.session import SessionLocal, engine
from app.main import app
from app.models.after_sales import AfterSaleEvent, AfterSaleRequest
from app.models.category import Category
from app.models.consumer_access import ConsumerSession, ConsumerSessionRevocation
from app.models.consumer_message import WechatSubscribeDelivery
from app.models.consumer_phone import ConsumerPhoneChallenge
from app.models.logistics import CarrierEvent, LogisticsEvent
from app.models.merchant import Merchant
from app.models.order import ConsumerOrder, MerchantOrder, OrderItem
from app.models.product import Product
from app.models.refund import RefundRecord
from app.models.store import Store
from app.models.user import User
from app.scripts import consumer_maintenance
from app.services import wechat_subscribe
from app.services.checkout import snapshot, snapshots

pytestmark = pytest.mark.skipif(os.environ.get("XIANLINJI_RUN_DB_TESTS") != "1", reason="Disposable PostgreSQL required")


def _count_queries(fn):
    queries = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        result = fn()
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)
    return result, len(queries)


def test_order_list_and_feed_batch_snapshots_constant_sql_and_parity():
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        owner = User(email=f"p2-m-{suffix}@example.com", password_hash="x")
        buyer = User(wechat_openid=f"wx-p2-{suffix}", nickname="性能测试买家")
        db.add_all([owner, buyer])
        db.flush()
        merchant = Merchant(
            owner_user_id=owner.id, business_name=f"批查农场-{suffix}",
            status="approved", qualification_status="approved",
        )
        db.add(merchant)
        db.flush()
        store = Store(merchant_id=merchant.id, name=f"批查门店-{suffix}", slug=f"batch-{suffix}", status="active")
        cat = Category(name=f"批查品类-{suffix}", slug=f"bcat-{suffix}")
        db.add_all([store, cat])
        db.flush()
        prod = Product(
            store_id=store.id, category_id=cat.id, name="现摘草莓",
            sku=f"P2-{suffix}", price=Decimal("38.00"), unit="盒",
            stock_quantity=50, status="on_sale", review_status="approved",
        )
        db.add(prod)
        db.flush()

        order_ids = []
        for idx in range(8):
            order = ConsumerOrder(
                user_id=buyer.id, client_request_id=uuid.uuid4(), request_fingerprint=uuid.uuid4().hex,
                total_amount=Decimal("38.00"), status="paid" if idx % 2 == 0 else "pending_payment",
                expires_at=now + timedelta(hours=1),
                created_at=now - timedelta(minutes=10 - idx),
                recipient_name="收货人", recipient_phone="13800138000",
                province="广东省", city="深圳市", district="南山区", address_detail=f"测试路 {idx} 号",
            )
            db.add(order)
            db.flush()
            child = MerchantOrder(
                consumer_order_id=order.id, store_id=store.id, store_name_snapshot=store.name,
                subtotal_amount=Decimal("38.00"), delivery_fee=Decimal("0.00"),
                status="shipped" if order.status == "paid" else "pending_payment",
            )
            db.add(child)
            db.flush()
            db.add(OrderItem(
                merchant_order_id=child.id, product_id=prod.id,
                product_name_snapshot=prod.name, product_sku_snapshot=prod.sku,
                unit_snapshot=prod.unit, unit_price=prod.price, quantity=1, line_total=Decimal("38.00"),
            ))
            db.add(LogisticsEvent(
                merchant_order_id=child.id, actor_user_id=owner.id,
                event_type="shipped", description="商家已发出包裹",
            ))
            for sequence in range(12):
                db.add(CarrierEvent(
                    merchant_order_id=child.id, provider_event_id=str(sequence),
                    event_type="in_transit", description=f"运输节点 {sequence}",
                    occurred_at=now + timedelta(minutes=sequence + 1),
                ))
            if idx % 2 == 0:
                for age in range(1, 51):
                    db.add(AfterSaleRequest(
                        merchant_order_id=child.id, consumer_user_id=buyer.id,
                        requested_amount=Decimal("38.00"), reason="旧申请", status="rejected",
                        created_at=now - timedelta(days=age),
                    ))
                case = AfterSaleRequest(
                    merchant_order_id=child.id, consumer_user_id=buyer.id,
                    requested_amount=Decimal("38.00"), reason="测试售后批量预加载验证用例",
                    kind="refund_only", status="approved_pending_refund" if idx == 0 else "requested",
                )
                db.add(case)
                db.flush()
                if idx == 0:
                    db.add(RefundRecord(
                        after_sale_request_id=case.id, consumer_order_id=order.id,
                        out_refund_no=uuid.uuid4().hex, original_transaction_id=uuid.uuid4().hex,
                        refund_cents=3800, total_cents=3800, state="succeeded", verified_at=now,
                    ))
                    # A newer rejection must not mask an earlier settled refund.
                    db.add(AfterSaleRequest(
                        merchant_order_id=child.id, consumer_user_id=buyer.id, requested_amount=Decimal("38.00"),
                        reason="最近一次申请", status="rejected", created_at=now + timedelta(days=1),
                    ))
                db.add(AfterSaleEvent(
                    request_id=case.id, actor_user_id=buyer.id, action="requested", note="提交售后",
                ))
            order_ids.append(order.id)
        token, _ = create_consumer_token(buyer.id)
        db.commit()

    # Parity check: batch snapshots() == [snapshot(o) for o in orders]
    with SessionLocal() as db:
        rows = db.scalars(select(ConsumerOrder).where(ConsumerOrder.id.in_(order_ids)).order_by(ConsumerOrder.created_at.desc())).all()
        batched = snapshots(db, rows, history_limit=1)
        singles = [snapshot(db, o, history_limit=1) for o in rows]
        assert batched == singles

    # Constant query count check: 2 orders vs 8 orders via HTTP endpoint
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    r2, q2 = _count_queries(lambda: client.get("/api/v1/consumer/orders?limit=2", headers=headers))
    r8, q8 = _count_queries(lambda: client.get("/api/v1/consumer/orders?limit=8", headers=headers))
    assert r2.status_code == 200 and len(r2.json()["items"]) == 2
    assert r8.status_code == 200 and len(r8.json()["items"]) == 8
    assert q8 <= 20, f"Expected constant batched queries (<=20), got {q8}"
    assert q8 == q2, f"Query count must be O(1) independent of page size: limit=2 -> {q2}, limit=8 -> {q8}"

    # Feed endpoint also batched
    rf, qf = _count_queries(lambda: client.post("/api/v1/consumer/orders/feed", headers=headers, json={"limit": 8}))
    assert rf.status_code == 200 and len(rf.json()["items"]) == 8
    assert qf <= 22, f"Expected constant batched feed queries (<=22), got {qf}"
    loaded = []
    def on_load(case, context):
        loaded.append(case.id)
    event.listen(AfterSaleRequest, "load", on_load)
    try:
        compact, qc = _count_queries(lambda: client.post(
            "/api/v1/consumer/orders/feed?compact=true", headers=headers, json={"limit": 8},
        ))
    finally:
        event.remove(AfterSaleRequest, "load", on_load)
    expected = copy.deepcopy(rf.json())
    for order in expected["items"]:
        for store in order["stores"]:
            assert len(store["logistics"]) == 13
            store["logistics"] = store["logistics"][-1:]
            assert store["logistics"][0]["description"] == "运输节点 11"
            if store["after_sale"]:
                store["after_sale"]["events"] = []
                store["after_sales"][0]["events"] = []
    assert compact.json() == expected
    refunded = expected["items"][-1]["stores"][0]
    assert refunded["after_sale_count"] == 52 and refunded["items"][0]["refundable_quantity"] == 0
    print(f"compact loaded {len(loaded)} of 205 after-sale records")
    assert len(loaded) <= 5
    assert qc < qf and len(compact.content) < len(rf.content)
    print(f"feed: SQL {qf} -> {qc}, bytes {len(rf.content)} -> {len(compact.content)}")
    detail = client.get(f"/api/v1/consumer/orders/{order_ids[0]}", headers=headers).json()["stores"][0]
    assert len(detail["logistics"]) == 13 and detail["after_sale_count"] == 52
    assert detail["after_sale"]["reason"] == "最近一次申请"
    assert len(detail["after_sales"][1]["events"]) == 1


def test_consumer_maintenance_cleanup_and_subscribe_retry(monkeypatch):
    now = datetime.now(timezone.utc)
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        user = User(wechat_openid=f"wx-maint-{suffix}", nickname="运维测试用户")
        db.add(user)
        db.flush()
        old_rev = ConsumerSessionRevocation(token_id=uuid.uuid4(), user_id=user.id, expires_at=now - timedelta(hours=1))
        live_rev = ConsumerSessionRevocation(token_id=uuid.uuid4(), user_id=user.id, expires_at=now + timedelta(hours=1))
        old_chal = ConsumerPhoneChallenge(
            id=uuid.uuid4(), user_id=user.id, session_version=0, purpose="login",
            phone_digest="a" * 64, code_digest="b" * 64, expires_at=now - timedelta(minutes=10),
        )
        live_chal = ConsumerPhoneChallenge(
            id=uuid.uuid4(), user_id=user.id, session_version=0, purpose="login",
            phone_digest="c" * 64, code_digest="d" * 64, expires_at=now + timedelta(minutes=10),
        )
        ancient_sess = ConsumerSession(
            token_id=uuid.uuid4(), user_id=user.id, provider="wechat",
            expires_at=now - timedelta(days=45),
        )
        recent_sess = ConsumerSession(
            token_id=uuid.uuid4(), user_id=user.id, provider="wechat",
            expires_at=now - timedelta(days=2),
        )
        delivery = WechatSubscribeDelivery(
            event_key=f"wxsub:retry:{suffix}", user_id=user.id, scene="order_shipped",
            template_id="TPL_RETRY", page="/pages/orders/index",
            payload={"thing1": {"value": "测试发货"}}, status="queued",
        )
        db.add_all([old_rev, live_rev, old_chal, live_chal, ancient_sess, recent_sess, delivery])
        db.commit()
        ids = (old_rev.token_id, live_rev.token_id, old_chal.id, live_chal.id, ancient_sess.token_id, recent_sess.token_id, delivery.id)

    # Simulate transient network error during WeChat subscribe dispatch -> retries until MAX_DELIVERY_ATTEMPTS
    fake_settings = wechat_subscribe.get_settings().model_copy(update={
        "wechat_appid": "wx_test_app",
        "wechat_appsecret": SecretStr("wx_test_secret"),
    })
    monkeypatch.setattr(wechat_subscribe, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(wechat_subscribe, "_fetch_access_token", lambda appid, secret: "fake_token")

    def boom(*args, **kwargs):
        raise httpx.ConnectError("transient timeout")

    monkeypatch.setattr(wechat_subscribe.httpx, "post", boom)

    pass1 = consumer_maintenance.run_once(dispatch_limit=50, cleanup_batch=500, session_retention_days=30)
    assert pass1["cleanup"]["revocations_deleted"] >= 1
    assert pass1["cleanup"]["challenges_deleted"] >= 1
    assert pass1["cleanup"]["sessions_deleted"] >= 1
    assert pass1["dispatch"]["retried"] >= 1
    assert consumer_maintenance.check_heartbeat() is True

    with SessionLocal() as db:
        assert db.get(ConsumerSessionRevocation, ids[0]) is None
        assert db.get(ConsumerSessionRevocation, ids[1]) is not None
        assert db.get(ConsumerPhoneChallenge, ids[2]) is None
        assert db.get(ConsumerPhoneChallenge, ids[3]) is not None
        assert db.get(ConsumerSession, ids[4]) is None
        assert db.get(ConsumerSession, ids[5]) is not None
        row = db.get(WechatSubscribeDelivery, ids[6])
        assert row.status == "queued" and row.attempts == 1

    # Immediate manual dispatches must not consume the retry budget.
    for minutes in (1, 2):
        consumer_maintenance.run_once()
        with SessionLocal() as db, db.begin():
            row = db.get(WechatSubscribeDelivery, ids[6])
            assert row.attempts == minutes
            delay = (row.retry_at - datetime.now(timezone.utc)).total_seconds()
            assert 60 * minutes - 15 < delay <= 60 * minutes + 2
            row.retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        consumer_maintenance.run_once()
    with SessionLocal() as db:
        row = db.get(WechatSubscribeDelivery, ids[6])
        assert row.status == "failed" and row.attempts == wechat_subscribe.MAX_DELIVERY_ATTEMPTS
        assert row.retry_at is None


def test_dispatch_skips_locked_head_and_preserves_unattempted_messages(monkeypatch):
    settings = wechat_subscribe.get_settings().model_copy(update={
        "wechat_appid": "wx-test", "wechat_appsecret": SecretStr("fake"),
    })
    monkeypatch.setattr(wechat_subscribe, "get_settings", lambda: settings)
    with SessionLocal() as db:
        user = User(wechat_openid=f"wx-worker-{uuid.uuid4()}")
        db.add(user)
        db.flush()
        rows = [WechatSubscribeDelivery(
            event_key=str(uuid.uuid4()), user_id=user.id, scene="order_shipped",
            template_id="tpl", page="/pages/orders/index", payload={}, status="queued",
            created_at=datetime.now(timezone.utc) - timedelta(days=10 - i),
        ) for i in range(3)]
        db.add_all(rows)
        db.commit()
        first, second, third = rows
        calls = []

        def send(token, *, openid, row):
            assert not db.in_transaction()
            calls.append(row.id)
            return {"errcode": 0}

        monkeypatch.setattr(wechat_subscribe, "_fetch_access_token", lambda *a: "fake-token")
        monkeypatch.setattr(wechat_subscribe, "_send_subscribe_request", send)
        with SessionLocal() as other:
            other.get(WechatSubscribeDelivery, first.id, with_for_update=True)
            result = wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=1)
            assert result["sent"] == 1 and calls == [second.id]

        def unavailable(*args):
            assert not db.in_transaction()
            raise httpx.ConnectError("simulated token outage")

        monkeypatch.setattr(wechat_subscribe, "_fetch_access_token", unavailable)
        result = wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=2)
        db.refresh(third)
        assert result["retried"] == 1 and third.attempts == 0
        monkeypatch.setattr(wechat_subscribe, "_fetch_access_token", lambda *a: "fake-token")
        result = wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=2)
        assert result["sent"] == 1 and calls == [second.id, third.id]
        db.refresh(first)
        assert first.status == "queued" and first.attempts == 1
        first.retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
        assert wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=1)["sent"] == 1
        assert calls == [second.id, third.id, first.id]


def test_request_id_header_generation_and_passthrough():
    client = TestClient(app)
    r1 = client.get("/health")
    assert r1.status_code == 200
    assert r1.headers.get("X-Request-Id") and len(r1.headers["X-Request-Id"]) == 32

    r2 = client.get("/health", headers={"X-Request-Id": "trace-phase2-ok_1.0"})
    assert r2.status_code == 200
    assert r2.headers.get("X-Request-Id") == "trace-phase2-ok_1.0"

    r3 = client.get("/health", headers={"X-Request-Id": "bad header with spaces!"})
    assert r3.status_code == 200
    assert r3.headers.get("X-Request-Id") != "bad header with spaces!"
    assert len(r3.headers["X-Request-Id"]) == 32


def test_wechat_subscribe_token_redis_cache_and_invalidation(monkeypatch):
    appid = f"wx-cache-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        buyer = User(wechat_openid=f"wx-cache-buyer-{uuid.uuid4()}")
        db.add(buyer)
        db.flush()
        d1 = WechatSubscribeDelivery(
            event_key=f"cache-evt-1-{uuid.uuid4()}",
            user_id=buyer.id,
            scene="order_shipped",
            template_id="tpl-cache",
            page="pages/orders/index",
            payload={"thing1": {"value": "first"}},
            status="queued",
        )
        d2 = WechatSubscribeDelivery(
            event_key=f"cache-evt-2-{uuid.uuid4()}",
            user_id=buyer.id,
            scene="order_shipped",
            template_id="tpl-cache",
            page="pages/orders/index",
            payload={"thing1": {"value": "second"}},
            status="queued",
        )
        db.add_all([d1, d2])
        db.commit()
        d1_id, d2_id = d1.id, d2.id

    fake_settings = wechat_subscribe.get_settings().model_copy(
        update={"wechat_appid": appid, "wechat_appsecret": SecretStr("secret-cache")}
    )
    monkeypatch.setattr(wechat_subscribe, "get_settings", lambda: fake_settings)

    token_fetches: list[str] = []
    send_tokens: list[str] = []

    def fake_get(url, **kwargs):
        seq = len(token_fetches) + 1
        tok = f"cached-token-{seq}"
        token_fetches.append(tok)
        return httpx.Response(200, json={"access_token": tok, "expires_in": 7200}, request=httpx.Request("GET", url))

    def fake_post(url, **kwargs):
        tok = kwargs["params"]["access_token"]
        send_tokens.append(tok)
        # First dispatch uses cached-token-1 cleanly; second dispatch simulates 40001 expired token once.
        if len(send_tokens) == 2 and tok == "cached-token-1":
            return httpx.Response(200, json={"errcode": 40001, "errmsg": "invalid credential"}, request=httpx.Request("POST", url))
        return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(wechat_subscribe.httpx, "get", fake_get)
    monkeypatch.setattr(wechat_subscribe.httpx, "post", fake_post)
    wechat_subscribe._invalidate_access_token(appid)

    try:
        with SessionLocal() as db:
            first = wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=1)
        assert first["sent"] == 1
        assert token_fetches == ["cached-token-1"]

        # Second dispatch reuses Redis cache, hits 40001, invalidates, fetches cached-token-2, and succeeds!
        with SessionLocal() as db:
            second = wechat_subscribe.dispatch_pending_subscribe_deliveries(db, limit=1)
        assert second["sent"] == 1
        assert token_fetches == ["cached-token-1", "cached-token-2"]
        assert send_tokens == ["cached-token-1", "cached-token-1", "cached-token-2"]

        with SessionLocal() as db:
            assert db.get(WechatSubscribeDelivery, d1_id).status == "sent"
            assert db.get(WechatSubscribeDelivery, d2_id).status == "sent"
    finally:
        wechat_subscribe._invalidate_access_token(appid)


def test_subscribe_uncertain_responses_and_credentials(monkeypatch, caplog):
    suffix = uuid.uuid4().hex
    appid, secret, token = "wx-" + suffix, "secret-" + suffix, "token-" + suffix
    settings = wechat_subscribe.get_settings().model_copy(update={
        "wechat_appid": appid, "wechat_appsecret": SecretStr(secret),
    })
    monkeypatch.setattr(wechat_subscribe, "get_settings", lambda: settings)
    caplog.set_level(logging.INFO, logger="httpx")
    logging.getLogger("httpx").info("HTTP Request: GET https://api.weixin.qq.com/cgi-bin/token?secret=%s", secret)
    with SessionLocal() as db:
        user = User(wechat_openid="wx-" + suffix)
        db.add(user)
        db.flush()
        delivery = WechatSubscribeDelivery(
            event_key=suffix, user_id=user.id, scene="order_shipped", template_id="tpl",
            page="/pages/orders/index", payload={}, status="queued",
        )
        db.add(delivery)
        db.commit()

        def unavailable(url, **kwargs):
            return httpx.Response(503, request=httpx.Request("GET", url, params=kwargs["params"]))

        monkeypatch.setattr(httpx, "get", unavailable)
        result = wechat_subscribe.dispatch_pending_subscribe_deliveries(db)
        assert result["retried"] >= 1
        db.refresh(delivery)
        assert delivery.status == "queued" and secret not in delivery.last_error
        delivery.retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

        monkeypatch.setattr(wechat_subscribe, "_fetch_access_token", lambda *a, **kw: token)
        responses = [(503, {}), (200, {}), (200, []), (200, {"errcode": False}),
                     (200, {"errcode": 43101, "errmsg": token})]
        calls = []

        def send(url, **kwargs):
            assert not db.in_transaction()
            calls.append(url)
            status, body = responses[len(calls) - 1]
            return httpx.Response(status, json=body, request=httpx.Request("POST", url, params=kwargs["params"]))

        monkeypatch.setattr(httpx, "post", send)
        for index, (_, body) in enumerate(responses):
            if index:
                delivery = WechatSubscribeDelivery(
                    event_key=f"{suffix}:{index}", user_id=user.id, scene="order_shipped",
                    template_id="tpl", page="/pages/orders/index", payload={}, status="queued",
                )
                db.add(delivery)
                db.commit()
            result = wechat_subscribe.dispatch_pending_subscribe_deliveries(db)
            db.refresh(delivery)
            expected = "failed" if body and body["errcode"] == 43101 else "unconfirmed"
            assert delivery.status == expected and delivery.sent_at is None
            assert token not in delivery.last_error and result[expected] == 1
        assert wechat_subscribe.dispatch_pending_subscribe_deliveries(db)["processed"] == 0
        assert len(calls) == len(responses)
        assert token not in caplog.text and secret not in caplog.text
