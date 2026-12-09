"""Persist and verify isolated sample commerce through the existing business API."""

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.core.consumer_auth import create_consumer_token
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import Category, Merchant, Product, Store, User
from app.models.consumer_address import ConsumerAddress
from app.models.live import LiveSession, LiveSessionProduct
from app.models.order import ConsumerOrder
from app.models.refund import RefundRecord
from app.scripts.storefront_test_login import DEMO_BUYER_ID, DEMO_BUYER_OPENID
from app.scripts.wechat_shop_preprod import (
    APPID, MERCHANT_EMAIL, ORDERS, PASSWORD, PLATFORM_EMAIL, SCENE, STORE, probe, validate_environment,
)
from app.services.live import utc_now
from app.services.payment_flow import amount_cents


def demo_id(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"xianlinji:preprod-business-demo:v1:{key}")


PEER = demo_id("pear-farm")
BUYER = DEMO_BUYER_ID
PROMOTER = demo_id("promoter")
ADDRESS = demo_id("address")
LIVE = demo_id("native-live")
PEER_EMAIL = "merchant.orchard@example.test"
MCHID = "PREPROD_SIMULATED"

# The existing WeChat Shop product remains unchanged for rollback rehearsals.
CATALOG = (
    ("bokchoy", STORE, "pilot-produce", "现摘小白菜", "500g", "12.80", 64, "on_sale", "approved"),
    ("tomato", STORE, "pilot-produce", "沙瓤番茄", "1kg", "18.60", 45, "on_sale", "approved"),
    ("corn", STORE, "pilot-specialty", "嫩甜玉米", "3 根", "15.90", 36, "on_sale", "approved"),
    ("carrot", STORE, "pilot-produce", "田间胡萝卜", "500g", "8.80", 3, "on_sale", "approved"),
    ("berry", PEER, "pilot-fruit", "山坡红颜草莓", "500g", "32.00", 24, "on_sale", "approved"),
    ("pear", PEER, "pilot-fruit", "山谷脆梨", "1kg", "21.90", 40, "on_sale", "approved"),
    ("dry", STORE, "pilot-specialty", "手作蔬菜干", "100g", "16.80", 12, "draft", "pending"),
    ("archived", PEER, "pilot-fruit", "往季蜜橘", "1kg", "19.00", 0, "off_sale", "approved"),
)

CASES = {
    "pending": ("待付款", "tomato", 2),
    "packing": ("待发货", "corn", 1),
    "shipping": ("配送中", "tomato", 1),
    "partial": ("已收货及按件退款", "bokchoy", 3),
    "requested": ("待审核售后", "carrot", 1),
    "approved": ("待平台退款", "corn", 1),
    "cancelled": ("已取消与库存释放", "tomato", 1),
    "multi": ("跨店拆单", "corn", 1),
}


def seed_catalog():
    with SessionLocal.begin() as db:
        if db.get(Store, STORE) is None:
            raise RuntimeError("请先启动隔离预发布环境")
        for uid, name, openid in ((BUYER, "演练消费者", DEMO_BUYER_OPENID),
                                  (PROMOTER, "演练推广员", "dev:preprod-business-promoter")):
            if db.get(User, uid) is None:
                db.add(User(id=uid, nickname=name, wechat_openid=openid))
        if db.get(User, demo_id("pear-owner")) is None:
            db.add(User(id=demo_id("pear-owner"), email=PEER_EMAIL, nickname="山谷果园运营",
                        password_hash=hash_password(PASSWORD)))
        db.flush()
        if db.get(Merchant, demo_id("pear-merchant")) is None:
            db.add(Merchant(id=demo_id("pear-merchant"), owner_user_id=demo_id("pear-owner"),
                            business_name="山谷预发布果园", status="approved", qualification_status="approved"))
            db.flush()
        if db.get(Store, PEER) is None:
            db.add(Store(id=PEER, merchant_id=demo_id("pear-merchant"), name="山谷预发布果园", slug="business-demo-orchard",
                         status="active", province="重庆市", city="重庆市", district="北碚区", description="隔离演练店铺"))
        if db.get(ConsumerAddress, ADDRESS) is None:
            db.add(ConsumerAddress(id=ADDRESS, user_id=BUYER, recipient_name="模拟收货人", recipient_phone="00000000000",
                                   province="重庆市", city="重庆市", district="渝北区", detail="仅供演练的模拟地址", is_default=True))
        for name, slug, rank in (("新鲜水果", "pilot-fruit", 2), ("地方特产", "pilot-specialty", 3)):
            if db.scalar(select(Category.id).where(Category.slug == slug)) is None:
                db.add(Category(name=name, slug=slug, sort_order=rank))
        db.flush()
        categories = dict(db.execute(select(Category.slug, Category.id)).all())
        for key, store, category, name, unit, price, stock, status, review in CATALOG:
            if db.get(Product, demo_id(key)) is None:
                db.add(Product(id=demo_id(key), store_id=store, category_id=categories[category], sku="PILOT-DEMO-" + key,
                               name=name, unit=unit, price=price, stock_quantity=stock, status=status, review_status=review,
                               review_submitted_at=utc_now() if review == "pending" else None,
                               origin_place="重庆渝北" if store == STORE else "重庆北碚", description="模拟商品，仅供业务演练"))
        db.flush()
        if db.get(LiveSession, LIVE) is None:
            db.add(LiveSession(id=LIVE, store_id=STORE, title="时令蔬菜直播演练", status="live", started_at=utc_now()))
            db.flush()
            db.add(LiveSessionProduct(session_id=LIVE, product_id=demo_id("bokchoy"), position=0))


def checked(client, method, path, *, expected=200, **kwargs):
    reply = client.request(method, "/api/v1" + path, **kwargs)
    if reply.status_code != expected:
        raise RuntimeError(f"{method} {path}: HTTP {reply.status_code}（预期 {expected}） {reply.text[:180]}")
    return reply.json() if reply.content else None


def login(client, role, address):
    data = checked(client, "POST", f"/{role}/auth/login", json={"email": address, "password": PASSWORD})
    return {"Authorization": f"Bearer {data['access_token']}"}


def consumer_headers(uid):
    token, _ = create_consumer_token(uid)
    return {"Authorization": f"Bearer {token}"}


def promotion(client, merchant, admin, promoter):
    path = "/consumer/affiliate"
    product = str(demo_id("bokchoy"))
    checked(client, "PUT", f"/merchant/affiliate/products/{product}", headers=merchant, json={"rate_bps": 1000})
    profile = checked(client, "POST", path + "/profile", headers=promoter)
    if profile["status"] != "approved":
        checked(client, "PUT", f"/platform/affiliate/profiles/{PROMOTER}", headers=admin,
                json={"status": "approved", "note": "预发布模拟推广审核"})
    link = checked(client, "POST", f"{path}/products/{product}/link", headers=promoter)
    return checked(client, "POST", "/affiliate/visit", json={"product_id": product, "ref": link["ref"]})["token"]


def order_for(client, buyer, case, product, quantity, promotion_token, live_token):
    request_id = demo_id(case)
    with SessionLocal() as db:
        existing = db.scalar(select(ConsumerOrder.id).where(ConsumerOrder.user_id == BUYER,
                                                            ConsumerOrder.client_request_id == request_id))
    if existing:
        return checked(client, "GET", f"/consumer/orders/{existing}", headers=buyer)
    items = [{"product_id": str(demo_id(product)), "quantity": quantity}]
    if case == "multi":
        items.append({"product_id": str(demo_id("berry")), "quantity": 1})
    payload = {"address_id": str(ADDRESS), "items": items}
    quote = checked(client, "POST", "/consumer/checkout/quote", headers=buyer, json=payload)
    payload.update(client_request_id=str(request_id), quote_token=quote["quote_token"], buyer_note="预发布模拟订单")
    if case == "partial":
        payload["promotion_tokens"] = {str(demo_id(product)): promotion_token}
        payload["live_tokens"] = {str(demo_id(product)): live_token}
    result = checked(client, "POST", "/consumer/orders", expected=201, headers=buyer, json=payload)
    again = checked(client, "POST", "/consumer/orders", expected=201, headers=buyer, json=payload)
    assert again["id"] == result["id"] and result["total_amount"] == quote["total_amount"]
    return result


class DemoGateway:
    """Provide deterministic provider facts to a TestClient only, never to a listening route."""

    mchid = MCHID
    appid = APPID

    def __init__(self, order_id):
        self.order_id = UUID(order_id)
        self.refund_data = None

    def decode_callback(self, headers, raw):
        with SessionLocal() as db:
            total = amount_cents(db.get(ConsumerOrder, self.order_id).total_amount)
        return f"DEMO-PAY-{self.order_id.hex}", {
            "out_trade_no": self.order_id.hex, "trade_state": "SUCCESS", "mchid": self.mchid, "appid": self.appid,
            "transaction_id": "DEMO-" + self.order_id.hex, "success_time": utc_now().isoformat(),
            "amount": {"total": total, "currency": "CNY"}, "payer": {"openid": "dev:preprod-business-buyer"},
        }

    def refund(self, out_refund_no, transaction_id, refund_cents, total_cents, notify_url):
        self.refund_data = {
            "out_refund_no": out_refund_no, "refund_id": "DEMO-RF-" + self.order_id.hex, "out_trade_no": self.order_id.hex,
            "transaction_id": transaction_id, "refund_status": "SUCCESS", "mchid": self.mchid,
            "amount": {"refund": refund_cents, "total": total_cents, "currency": "CNY"},
        }
        return {**self.refund_data, "status": "PROCESSING", "create_time": utc_now().isoformat()}

    def decode_refund_callback(self, headers, raw):
        return f"DEMO-REFUND-{self.order_id.hex}", self.refund_data


def paid(sandbox, order):
    if order["status"] == "paid":
        return
    assert order["status"] == "pending_payment"
    with SessionLocal.begin() as db:
        row = db.get(ConsumerOrder, UUID(order["id"]), with_for_update=True)
        if row.payment_initiated_at is None:
            row.payment_initiated_at = utc_now()
    with patch("app.api.v1.routes.payments.WechatPay", return_value=DemoGateway(order["id"])):
        for _ in range(2):
            checked(sandbox, "POST", "/payments/wechat/notify", expected=204, content=b"preprod-verified-payment")


def ship(client, merchant, child):
    path = f"/merchant/orders/{child['id']}"
    if child["status"] == "awaiting_fulfillment":
        child = checked(client, "POST", path + "/ship", headers=merchant,
                        json={"carrier": "演练快递", "tracking_number": "DEMO" + child["id"][:8]})
    if child["status"] == "shipped" and {event["event_type"] for event in child["logistics"]} <= {"shipped"}:
        checked(client, "POST", path + "/logistics", headers=merchant,
                json={"event_type": "picked_up", "description": "承运人模拟揽收"})


def request_sale(client, merchant, buyer, child, case):
    ticket = child["after_sale"]
    if ticket is None:
        ticket = checked(client, "POST", f"/consumer/merchant-orders/{child['id']}/after-sale", expected=201, headers=buyer,
                         json={"reason": "演练：一件商品包装破损", "client_request_id": str(demo_id(case + "-sale")),
                               "items": [{"order_item_id": child["items"][0]["id"], "quantity": 1}]})
    if case != "requested" and ticket["status"] == "requested":
        ticket = checked(client, "POST", f"/merchant/after-sales/{ticket['id']}/review", headers=merchant,
                         json={"decision": "approved", "note": "演练：确认按一件商品退款"})
    return ticket


def refund(sandbox, order, ticket, admin):
    if ticket["funds_settled"]:
        return
    fake = DemoGateway(order["id"])
    settings = SimpleNamespace(wechat_pay_refund_notify_url="https://pilot.example.test/api/v1/payments/wechat/refund-notify")
    path = f"/platform/refunds/{ticket['id']}/submit"
    with patch("app.api.v1.routes.refunds.WechatPay", return_value=fake), patch("app.api.v1.routes.refunds.get_settings", return_value=settings):
        reply = checked(sandbox, "POST", path, headers=admin)
        assert reply["refund"]["status"] == "processing"
        if fake.refund_data is None:
            with SessionLocal() as db:
                record = db.get(RefundRecord, UUID(reply["refund"]["id"]))
                assert record.wx_refund_id == "DEMO-RF-" + fake.order_id.hex
                fake.refund(record.out_refund_no, record.original_transaction_id,
                            record.refund_cents, record.total_cents, settings.wechat_pay_refund_notify_url)
        for _ in range(2):
            checked(sandbox, "POST", "/payments/wechat/refund-notify", expected=204, content=b"preprod-verified-refund")


def stock(product):
    with SessionLocal() as db:
        return db.get(Product, demo_id(product)).stock_quantity


def run_cases(client, sandbox, merchant, admin, buyer, promotion_token, live_token):
    results = {}
    for key, (label, product, quantity) in CASES.items():
        stock_before = stock(product)
        order = order_for(client, buyer, key, product, quantity, promotion_token, live_token)
        detail = f"/consumer/orders/{order['id']}"
        checked(client, "GET", detail, expected=404, headers=consumer_headers(PROMOTER))
        if key == "cancelled" and order["status"] == "pending_payment":
            reserved_stock = stock(product)
            checked(client, "POST", detail + "/cancel", headers=buyer)
            assert stock(product) == reserved_stock + quantity
            # A newly created checkout already reserved stock, which must now be back to its starting level.
            assert stock(product) >= stock_before
        if key not in ("pending", "cancelled"):
            paid(sandbox, order)
            order = checked(client, "GET", detail, headers=buyer)
            assert order["status"] == "paid"
            child = next(item for item in order["stores"] if item["store_id"] == str(STORE))
            if key in ("shipping", "partial"):
                ship(client, merchant, child)
                child = next(item for item in checked(client, "GET", detail, headers=buyer)["stores"]
                             if item["store_id"] == str(STORE))
                if key == "partial" and child["status"] == "shipped":
                    received = checked(client, "POST", f"/consumer/merchant-orders/{child['id']}/confirm-receipt", headers=buyer)
                    child = received["stores"][0]
            if key in ("requested", "approved", "partial"):
                ticket = request_sale(client, merchant, buyer, child, key)
                if key == "partial":
                    refund(sandbox, order, ticket, admin)
        order = checked(client, "GET", detail, headers=buyer)
        results[key] = {"label": label, **order}
    return results


def verify_cases(client, results, merchant, peer, admin, buyer, promoter):
    checks = []
    public = checked(client, "GET", "/products", params={"limit": 50})
    visible = {item["id"] for item in public["items"]}
    for key, _, _, _, _, _, _, status, review in CATALOG:
        assert (str(demo_id(key)) in visible) == (status == "on_sale" and review == "approved")
    order_view = checked(client, "GET", "/consumer/orders", params={"limit": 50}, headers=buyer)
    assert {row["id"] for row in results.values()} <= {row["id"] for row in order_view["items"]}
    checks.append("商品公开范围、审核隔离、消费者查看本人订单")

    assert results["pending"]["status"] == "pending_payment"
    assert results["cancelled"]["status"] == "cancelled"
    assert results["packing"]["stores"][0]["status"] == "awaiting_fulfillment"
    shipped = results["shipping"]["stores"][0]
    assert shipped["status"] == "shipped" and any(row["event_type"] == "picked_up" for row in shipped["logistics"])
    checks.append("结算报价、重复下单幂等、待付款、模拟付款、库存归还及发货物流")

    cross_store = {child["store_id"]: child["id"] for child in results["multi"]["stores"]}
    assert set(cross_store) == {str(STORE), str(PEER)}
    for house, other_house, headers in ((STORE, PEER, merchant), (PEER, STORE, peer)):
        checked(client, "GET", "/merchant/orders/" + cross_store[str(house)], headers=headers)
        checked(client, "GET", "/merchant/orders/" + cross_store[str(other_house)], expected=404, headers=headers)
    checks.append("跨店拆单、商家只能读取本店子订单")

    child = results["partial"]["stores"][0]
    after_sale = child["after_sale"]
    assert child["status"] == "completed" and child["items"][0]["refundable_quantity"] == 2
    assert after_sale["scope"] == "items" and after_sale["items"][0]["quantity"] == 1
    assert after_sale["refund"]["status"] == "succeeded" and Decimal(after_sale["refund"]["amount"]) == Decimal("12.80")
    assert results["requested"]["stores"][0]["after_sale"]["status"] == "requested"
    approved = results["approved"]["stores"][0]["after_sale"]
    queue = checked(client, "GET", "/platform/refunds", headers=admin)
    assert any(item["request_id"] == approved["id"] and item["refund"] is None for item in queue["items"])
    checks.append("收货、商家售后审核、平台待退款队列、按数量部分退款及回调幂等")

    ledger = checked(client, "GET", "/consumer/affiliate/ledger", headers=promoter)
    amounts = {row["kind"]: Decimal(row["amount"]) for row in ledger["items"]}
    assert ledger["total"] == 2 and amounts == {"earned": Decimal("3.84"), "reversed": Decimal("-1.28")}
    attributed = checked(client, "GET", "/merchant/orders", headers=merchant, params={"live_session_id": str(LIVE)})
    assert child["id"] in {row["id"] for row in attributed["items"]}
    checks.append("推广佣金入账与冲回、站内直播成交归因")

    catalog_queue = checked(client, "GET", "/platform/products", headers=admin, params={"status": "pending"})
    assert any(item["id"] == str(demo_id("dry")) for item in catalog_queue["items"])
    analytics = checked(client, "GET", "/platform/analytics/overview", headers=admin)
    assert analytics["summary"]["paid_orders"] >= 6 and analytics["summary"]["refund_success_count"] >= 1
    shop = checked(client, "GET", "/platform/wechat-shop/records/orders", headers=admin, params={"store_id": str(STORE)})
    scene = checked(client, "GET", f"/platform/live/sessions/{SCENE}", headers=admin)
    assert set(ORDERS) <= {row["order_id"] for row in shop["items"]} and scene["shop_metrics"]["paid_orders"] >= 2
    assert probe()["published_periods"] >= 1
    assert not checked(client, "GET", "/payments/capabilities")["wechat_pay_enabled"]
    checks.append("平台审核列表、经营统计、模拟微信小店订单同步、直播归因及账期")
    return checks


def main():
    validate_environment()
    from app.main import app

    # Serialize the fixture runner while allowing its participant APIs to use their own transactions.
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(hashtextextended('xianlinji-preprod-business-demo', 0))"))
        try:
            seed_catalog()
            with httpx.Client(base_url="http://web", timeout=15, trust_env=False) as client, TestClient(app) as sandbox:
                merchant = login(client, "merchant", MERCHANT_EMAIL)
                peer = login(client, "merchant", PEER_EMAIL)
                admin = login(client, "platform", PLATFORM_EMAIL)
                buyer, promoter = consumer_headers(BUYER), consumer_headers(PROMOTER)
                promotion_token = promotion(client, merchant, admin, promoter)
                live = checked(client, "POST", "/live/visit", json={"session_id": str(LIVE), "product_id": str(demo_id("bokchoy"))})
                assert live["token"]
                results = run_cases(client, sandbox, merchant, admin, buyer, promotion_token, live["token"])
                checks = verify_cases(client, results, merchant, peer, admin, buyer, promoter)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(hashtextextended('xianlinji-preprod-business-demo', 0))"))
    print(json.dumps({
        "merchant_stores": 2,
        "new_catalog_records": len(CATALOG),
        "shop_order_ids": list(ORDERS),
        "live_session": str(LIVE),
        "passed": checks,
        "orders": [{"scenario": row["label"], "id": row["id"], "total": row["total_amount"], "status": row["status"],
                    "child_ids": [child["id"] for child in row["stores"]]} for row in results.values()],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
