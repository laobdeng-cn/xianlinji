"""Isolated preproduction fixture and probes. Never uses a real WeChat transport."""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import httpx
from sqlalchemy import func, select, text

from app.core.cache import redis_client
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Category, Merchant, Product, Store, User
from app.models.live import LiveSession, LiveSessionProduct, WechatShopProductBinding
from app.models.wechat_shop_alert import WechatShopAlert
from app.models.wechat_shop_period import WechatShopPeriod
from app.models.wechat_shop_trade import WechatShopLiveBinding, WechatShopOrder, WechatShopSync
from app.services import wechat_shop_connection, wechat_shop_period, wechat_shop_pilot, wechat_shop_settlement, wechat_shop_sync
from app.services.live import utc_now
from app.services.wechat_shop import WechatShop
from app.services.wechat_shop_alerts import monitor_heartbeat
from app.services.wechat_shop_settlement import published_through
from app.services.wechat_shop_worker import HEARTBEAT_KEYS, worker_heartbeats

STORE = UUID("10000000-0000-4000-8000-000000000001")
SCENE = UUID("10000000-0000-4000-8000-000000000002")
APPID = "wx0123456789abcdef"
FINDER = "sphPilotPreview"
LIVE_ID = "export/pilot-preprod"
PRODUCT = "90071992547449001"
SKU = "90071992547449002"
ORDERS = ("190300000000040001", "190300000000040002")
PAGE = "pilot-page-two"
GATE = "wechat-shop-pilot:fixture:gate"
ANCHOR = "wechat-shop-pilot:fixture:anchor"
MERCHANT_EMAIL = "merchant.pilot@example.test"
PLATFORM_EMAIL = "platform.pilot@example.test"
PASSWORD = "Local-Pilot-Preview-2026"


def validate_environment() -> None:
    settings = get_settings()
    if (os.environ.get("XIANLINJI_PREPROD_SIMULATED") != "1" or settings.postgres_host != "postgres"
            or settings.postgres_user != "pilot" or not settings.postgres_db.startswith("pilot")
            or not settings.redis_url.startswith("redis://redis:6379/")
            or settings.wechat_pay_enabled or settings.wechat_shipping_enabled or settings.affiliate_manual_payout_enabled):
        raise SystemExit("This fixture requires the isolated simulated pilot stack.")


def seed() -> None:
    now = utc_now()
    with SessionLocal.begin() as db:
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("wechat-shop-preprod-seed", 0))))
        if db.get(Store, STORE) is None:
            owner = User(email=MERCHANT_EMAIL, password_hash=hash_password(PASSWORD), nickname="预发布农场")
            reviewer = User(email=PLATFORM_EMAIL, password_hash=hash_password(PASSWORD),
                            nickname="预发布审核员", is_platform_admin=True)
            category = Category(name="时令果蔬", slug="pilot-produce", sort_order=1)
            db.add_all([owner, reviewer, category])
            db.flush()
            merchant = Merchant(owner_user_id=owner.id, business_name="青禾预发布农场", status="approved",
                                qualification_status="approved")
            db.add(merchant)
            db.flush()
            db.add(Store(id=STORE, merchant_id=merchant.id, name="青禾预发布农场", slug="pilot-farm",
                         status="active", description="隔离的微信小店预发布演练"))
            db.flush()
            connection = wechat_shop_connection.save_connection(
                db, STORE, wechat_shop_connection.configured_shops()[STORE], "connected", "青禾演练小店",
            )
            connection.checked_at = now - timedelta(minutes=12)
            product = Product(store_id=STORE, category_id=category.id, sku="PREPROD-FARM-PRODUCE", name="青禾鲜蔬小篮",
                              unit="1 篮", price=Decimal("29.00"), list_price=Decimal("32.00"), stock_quantity=100,
                              status="on_sale", review_status="approved")
            show = LiveSession(id=SCENE, title="青禾农场 · 预发布演练场", store_id=STORE, status="ended",
                               started_at=now - timedelta(minutes=30), ended_at=now - timedelta(minutes=10),
                               wechat_finder_id=FINDER, wechat_feed_id="preview-feed", wechat_nonce_id="preview-nonce")
            db.add_all([product, show])
            db.flush()
            db.add_all([
                LiveSessionProduct(session_id=SCENE, product_id=product.id, position=0),
                WechatShopProductBinding(product_id=product.id, shop_appid=APPID, shop_product_id=PRODUCT, shop_sku_id=SKU,
                                         verification_status="verified", verification_generation=connection.generation, checked_at=now),
                WechatShopLiveBinding(session_id=SCENE, store_id=STORE, shop_appid=APPID, finder_id=FINDER,
                                      live_id=LIVE_ID, title=show.title, started_at=show.started_at, verified_at=now),
                WechatShopPeriod(store_id=STORE, shop_appid=APPID, day=published_through(now).date() - timedelta(days=1),
                                 due_at=now),
            ])
        show = db.get(LiveSession, SCENE)
        anchor = int((show.started_at + timedelta(minutes=5)).timestamp())
    redis_client.set(ANCHOR, str(anchor), nx=True)
    redis_client.set(GATE, "hold" if os.environ.get("XIANLINJI_PILOT_HOLD_ORDERS") == "1" else "ready", nx=True)


def fake_provider(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    body = json.loads(request.content) if request.content else {}
    anchor = int(redis_client.get(ANCHOR))
    if path.endswith("/stable_token"):
        return httpx.Response(200, json={"access_token": "synthetic-preview-token", "expires_in": 7200})
    if path.endswith("/basics/info/get"):
        payload = {"info": {"nickname": "青禾演练小店"}}
    elif path.endswith("/product/list/get"):
        payload = {"product_ids": [PRODUCT]}
    elif path.endswith("/product/get"):
        payload = {"product": {"product_id": PRODUCT, "title": "青禾鲜蔬小篮", "status": 5,
                               "skus": [{"sku_id": SKU, "status": 5, "sku_attrs": [{"attr_value": "1 篮"}]}]}}
    elif path.endswith("/order/list/get"):
        window = body["update_time_range"]
        if body.get("next_key") == PAGE:
            if redis_client.get(GATE) == "hold":
                return httpx.Response(200, json={"errcode": -1})
            payload = {"order_id_list": [ORDERS[1]], "has_more": False}
        elif window["start_time"] <= anchor <= window["end_time"]:
            payload = {"order_id_list": [ORDERS[0]], "has_more": True, "next_key": PAGE}
        else:
            payload = {"order_id_list": [], "has_more": False}
    elif path.endswith("/order/get") and body.get("order_id") in ORDERS:
        order_id = body["order_id"]
        payload = {"order": {"order_id": order_id, "status": 100, "create_time": anchor - 5, "update_time": anchor,
                             "order_detail": {
                                 "price_info": {"order_price": 2900, "freight": 0},
                                 "pay_info": {"pay_time": anchor - 2, "transaction_id": "simulated-" + order_id},
                                 "ext_info": {"order_scene": 2, "finder_id": FINDER, "live_id": LIVE_ID},
                                 "product_infos": [{"product_id": PRODUCT, "sku_id": SKU, "sku_cnt": 1, "sale_price": 2900,
                                                    "title": "青禾鲜蔬小篮", "sku_attrs": [{"attr_value": "1 篮"}]}],
                             }}}
    elif path.endswith("/getaftersalelist"):
        payload = {"after_sale_order_id_list": [], "has_more": False}
    elif path.endswith("/getfundsflowlist"):
        payload = {"flow_ids": [], "has_more": False}
    elif path.endswith("/listorderflow"):
        payload = {"data_list": [{"order_id": body["order_id"], "order_settle_state": 1}], "page_ctx": ""}
    elif path.endswith("/live/list/get"):
        payload = {"live_list": [{"live_id": LIVE_ID, "live_title": "青禾农场 · 预发布演练场", "live_time": str(anchor)}]}
    else:
        return httpx.Response(200, json={"errcode": -1})
    return httpx.Response(200, json={"errcode": 0, **payload})


def install_simulator() -> None:
    client = WechatShop(httpx.Client(transport=httpx.MockTransport(fake_provider)))
    from app.api.v1.routes import live, wechat_shop_live

    for module in (live, wechat_shop_live, wechat_shop_sync, wechat_shop_period, wechat_shop_settlement):
        module.wechat_shop_client = lambda: client


def release_state() -> dict:
    with SessionLocal() as db:
        return {"release": os.environ["XIANLINJI_PREPROD_RELEASE"], "database": db.scalar(text("SELECT current_database()")),
                "schema": db.scalar(text("SELECT version_num FROM alembic_version"))}


def probe() -> dict:
    with SessionLocal() as db:
        order_ids = list(db.scalars(select(WechatShopOrder.order_id).where(WechatShopOrder.store_id == STORE)
                                    .order_by(WechatShopOrder.order_id)))
        sync = db.get(WechatShopSync, (STORE, APPID, "orders"))
        alerts = db.execute(select(WechatShopAlert.id, WechatShopAlert.status).where(
            WechatShopAlert.store_id == STORE, WechatShopAlert.kind == "worker", WechatShopAlert.subject == "orders",
        ).order_by(WechatShopAlert.opened_at, WechatShopAlert.id))
        published = db.scalar(select(func.count()).select_from(WechatShopPeriod)
                              .where(WechatShopPeriod.store_id == STORE, WechatShopPeriod.published_generation.is_not(None)))
        return {**release_state(), "order_ids": order_ids, "cursor": sync.cursor if sync else None,
                "checkpoint": sync.checkpoint if sync else None, "worker_alerts": {str(alert_id): status for alert_id, status in alerts},
                "published_periods": published, "marker": db.get(Store, STORE).description}


def smoke() -> None:
    with httpx.Client(base_url="http://web", timeout=8, trust_env=False) as client:
        client.get("/health/dependencies").raise_for_status()
        client.get("/platform-review").raise_for_status()
        client.get("/wechat-shop-operations/readiness").raise_for_status()
        public_route = client.get(f"/api/v1/live/sessions/{SCENE}")
        with SessionLocal() as db:
            _, public_id = wechat_shop_pilot.public_gate(db)
        assert public_route.status_code == (200 if public_id == SCENE else 404)
        for role, login in (("merchant", MERCHANT_EMAIL), ("platform", PLATFORM_EMAIL)):
            root = f"/api/v1/{role}"
            auth = client.post(root + "/auth/login", json={"email": login, "password": PASSWORD}).raise_for_status()
            headers = {"Authorization": f"Bearer {auth.json()['access_token']}"}
            detail = client.get(f"{root}/wechat-shop/operations/readiness/{STORE}", headers=headers).raise_for_status().json()
            assert detail["store"]["appid"] == APPID
            assert len(detail["manual"]) == 4
            if role == "platform":
                client.get(root + "/wechat-shop/operations/pilot", headers=headers).raise_for_status()
            scene = client.get(f"{root}/live/sessions/{SCENE}", headers=headers).raise_for_status().json()
            assert scene["wechat_channels"]["finder_id"] == FINDER
            assert scene["products"][0]["wechat_shop"]["shop_product_id"] == PRODUCT
        print("Merchant, platform, pilot visibility and readiness routes OK.")


def fresh(stamp: datetime | None) -> bool:
    return stamp is not None and utc_now() - stamp < timedelta(minutes=3)


def main() -> int:
    validate_environment()
    operation = sys.argv.pop(1) if len(sys.argv) > 1 else ""
    if operation == "seed":
        seed()
    elif operation == "sync":
        from app.scripts.sync_wechat_shop import main as watch_sync

        install_simulator()
        sys.argv.insert(1, "--watch")
        return watch_sync()
    elif operation == "probe":
        print(json.dumps(probe(), ensure_ascii=False))
    elif operation == "smoke":
        smoke()
    elif operation == "release-gate":
        redis_client.set(GATE, "ready")
    elif operation == "expire-heartbeats":
        redis_client.delete(*HEARTBEAT_KEYS.values())
    elif operation == "mark":
        with SessionLocal.begin() as db:
            db.get(Store, STORE).description = "候选版发布演练标记"
    elif operation == "worker-health":
        return int(not all(fresh(stamp) for stamp in worker_heartbeats().values()))
    elif operation == "alert-health":
        stamp = monitor_heartbeat()
        return int(not stamp or not fresh(datetime.fromisoformat(stamp).astimezone(timezone.utc)))
    else:
        raise SystemExit("Unknown preproduction fixture operation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

validate_environment()
install_simulator()
from app.main import app

app.add_api_route("/health/preprod", release_state, methods=["GET"])

if os.environ.get("XIANLINJI_STOREFRONT_TEST_LOGIN_PORT"):
    from app.scripts.storefront_test_login import router as storefront_test_router

    app.include_router(storefront_test_router)
