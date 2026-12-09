"""Read-only release preflight and sample verification for an authorized first shop."""

import argparse
import ipaddress
import json
import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import any_, exists, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.cache import redis_client
from app.core.config import BACKEND_DIR, get_settings
from app.db.session import SessionLocal
from app.models.after_sales import AfterSaleRequest
from app.models.live import LiveSession
from app.models.order import ConsumerOrder, MerchantOrder
from app.models.payment_notification import PaymentNotification
from app.models.refund import RefundEvent, RefundRecord
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_period import WechatShopPeriod, WechatShopPeriodFlow
from app.models.wechat_shop_trade import WechatShopLiveBinding, WechatShopOrder, WechatShopRefund
from app.services.live import utc_now
from app.services.wechat_shop import APPID_PATTERN, ISSUE_LABELS, ShopAPIError, configured_shops, verify_mapping, wechat_shop_client
from app.services.wechat_shop_alerts import monitor_heartbeat
from app.services.wechat_shop_live import exact_live_source
from app.services.wechat_shop_pilot import current_event, exposure_for
from app.services.wechat_shop_readiness import readiness
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES
from app.services.wechat_shop_worker import worker_heartbeats
from app.services.wechatpay import WechatPay, configured as pay_capability

PAY_NOTIFY = "/api/v1/payments/wechat/notify"
REFUND_NOTIFY = "/api/v1/payments/wechat/refund-notify"


def public_https(value: str | None, path: str = "") -> str | None:
    if not value:
        return None
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.port is not None or parsed.username is not None
                or parsed.query or parsed.fragment or "." not in host or host.endswith((".local", ".localhost", ".internal"))
                or parsed.path not in ((path,) if path else ("", "/"))):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
                return None
        return f"https://{parsed.netloc}{path}"
    except ValueError:
        return None


def result(key: str, label: str, passed: bool | None, detail: str) -> dict:
    return {"id": key, "label": label, "status": "manual" if passed is None else "passed" if passed else "blocked",
            "detail": detail}


def check_tls(origin: str, pay: str | None, refund: str | None, enabled: bool) -> list[dict]:
    checks = []
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
        try:
            health = client.get(origin + "/health/dependencies")
            capable = client.get(origin + "/api/v1/payments/capabilities")
            ready = health.is_success and health.json().get("services") == {"postgres": "ok", "redis": "ok"}
            parity = capable.is_success and capable.json().get("wechat_pay_enabled") is enabled
        except (httpx.HTTPError, ValueError, AttributeError):
            ready, parity = False, False
        checks.append(result("tls", "HTTPS 上的 API 与依赖健康", ready and parity,
                             "已核对数据库、Redis 和支付配置状态" if ready and parity else "无法从该入口核对联调 API 配置"))
        for key, label, url in (("payment_route", "支付通知路由", pay), ("refund_route", "退款通知路由", refund)):
            try:
                response = client.get(url) if url else None
                allow = response.headers.get("allow", "") if response is not None else ""
                reachable = response is not None and response.status_code == 405 and "POST" in {
                    method.strip() for method in allow.upper().split(",")
                }
            except httpx.HTTPError:
                reachable = False
            checks.append(result(key, label, reachable, "HTTPS 路由接受 POST，回调签名和送达仍须从真实单据验证"
                                 if reachable else "核对通知地址、HTTPS 入口和路由"))
    return checks


def local_checks(args):
    settings = get_settings()
    shops = configured_shops()
    secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
    checks = [
        result("jwt", "服务端登录签名", len(secret) >= 32, "JWT_SECRET 至少 32 字符"),
        result("miniapp", "微信小程序登录配置", bool(re.fullmatch(APPID_PATTERN, settings.wechat_appid or "")
               and settings.wechat_appsecret and settings.wechat_appsecret.get_secret_value().strip()),
               "核对专用小程序 AppID 与服务端 AppSecret"),
        result("launch_safety", "真实联调权限", not settings.consumer_dev_auth_enabled
               and not settings.affiliate_manual_payout_enabled and not settings.affiliate_sandbox_payout_enabled,
               "消费者开发登录、手工佣金打款和模拟出款均保持关闭"),
        result("shop_configuration", "首店小店授权配置", len(shops) == 1 and args.store in shops,
               "设置选定店铺对应的唯一小店配置"),
    ]
    pay = public_https(settings.wechat_pay_notify_url, PAY_NOTIFY)
    refund = public_https(settings.wechat_pay_refund_notify_url, REFUND_NOTIFY)
    try:
        WechatPay()
        pay_ready = True
        payment_detail = "商户支付配置和 RSA 密钥已加载"
    except HTTPException as problem:
        pay_ready, payment_detail = False, str(problem.detail)
    except ValueError:
        pay_ready, payment_detail = False, "微信支付配置格式无效，请检查通知地址和密钥设置"
    checks += [
        result("native_payment", "站内微信支付与退款配置", pay_ready and bool(pay and refund),
               payment_detail if not pay_ready or (pay and refund) else "请填写独立的 HTTPS 支付和退款回调地址"),
        result("origin", "真实联调 HTTPS 地址", bool(args.origin), "已指定可探测的 HTTPS 入口" if args.origin else "请指定 --origin"),
    ]
    try:
        redis_ok = bool(redis_client.ping())
    except RedisError:
        redis_ok = False
    checks.append(result("redis", "Redis 连通性", redis_ok, "检查同步及告警所用 Redis"))
    if redis_ok:
        cutoff = utc_now() - timedelta(minutes=3)
        try:
            monitor = monitor_heartbeat()
            fresh = bool(monitor and datetime.fromisoformat(monitor) > cutoff
                         and all(stamp and stamp > cutoff for stamp in worker_heartbeats().values()))
        except (TypeError, ValueError, RedisError):
            fresh = False
        checks.append(result("workers", "同步与告警进程心跳", fresh, "核对订单、售后、结算及告警最近三分钟的心跳"))
    return checks, shops.get(args.store), pay, refund


def sample_checks(db, args, scene, appid) -> list[dict]:
    checks = []
    if args.shop_order:
        order = db.scalar(select(WechatShopOrder).join(WechatShopLiveBinding, exact_live_source()).where(
            WechatShopLiveBinding.session_id == scene.id, WechatShopOrder.order_id == args.shop_order,
            WechatShopOrder.shop_appid == appid, WechatShopOrder.cash_paid.is_(True),
            WechatShopOrder.order_amount_cents > 0,
        ))
        checks.append(result("shop_order", "小店实付与本场归因", order is not None,
                             f"已归因成交 {order.order_amount_cents} 分" if order else "此场暂未确认该实付单"))
        if args.shop_refund:
            refund = db.scalar(select(WechatShopRefund).where(
                WechatShopRefund.store_id == scene.store_id, WechatShopRefund.shop_appid == appid,
                WechatShopRefund.order_id == args.shop_order, WechatShopRefund.refund_id == args.shop_refund,
                WechatShopRefund.status.in_(REFUND_SUCCESSES),
            ))
            partial = bool(order and order.order_amount_cents and refund and refund.amount_cents
                           and refund.amount_cents < order.order_amount_cents)
            checks.append(result("shop_refund", "小店部分退款快照", partial,
                                 f"退款 {refund.amount_cents} 分" if partial else "尚未核对到该订单的成功部分退款"))
            flow = db.scalar(select(exists().where(
                WechatShopPeriod.store_id == scene.store_id, WechatShopPeriod.shop_appid == appid,
                WechatShopPeriod.day == args.day, WechatShopPeriodFlow.period_id == WechatShopPeriod.id,
                WechatShopPeriodFlow.generation == WechatShopPeriod.published_generation,
                args.shop_refund == any_(WechatShopPeriodFlow.refund_refs), WechatShopPeriodFlow.dirty.is_(False),
                WechatShopPeriodFlow.order_snapshot_id == (order.id if order else None),
            ))) if order else False
            checks.append(result("shop_period_sample", "小店退款已进入所选账期", bool(flow),
                                 "已找到所选公开账期的关联流水" if flow else "核对记账日和对应账期流水"))
    if args.native_order:
        parent = db.scalar(select(ConsumerOrder).join(MerchantOrder).where(
            ConsumerOrder.id == args.native_order, MerchantOrder.store_id == scene.store_id,
            ConsumerOrder.status == "paid", ConsumerOrder.wx_transaction_id.is_not(None),
            ConsumerOrder.payment_exception.is_(None),
            ConsumerOrder.wx_pay_appid == get_settings().wechat_appid,
            ConsumerOrder.wx_pay_mchid == get_settings().wechat_pay_mchid,
        ))
        received = bool(parent and db.scalar(select(exists().where(
            PaymentNotification.consumer_order_id == parent.id, PaymentNotification.transaction_id == parent.wx_transaction_id,
            PaymentNotification.outcome.in_(("applied", "duplicate")),
        ))))
        checks.append(result("native_callback", "站内订单收到支付回调", received,
                             "已找到原交易对应的验签记录" if received else "未匹配付款订单或支付回调记录"))
        if args.native_refund:
            refund = db.scalar(select(RefundRecord).join(AfterSaleRequest).join(MerchantOrder).where(
                RefundRecord.consumer_order_id == parent.id, RefundRecord.out_refund_no == args.native_refund,
                MerchantOrder.store_id == scene.store_id, MerchantOrder.consumer_order_id == parent.id,
                RefundRecord.original_transaction_id == parent.wx_transaction_id,
                RefundRecord.state == "succeeded", RefundRecord.verified_at.is_not(None),
            )) if parent else None
            received = bool(refund and db.scalar(select(exists().where(
                RefundEvent.refund_id == refund.id, RefundEvent.source == "callback",
                RefundEvent.provider_event_id.is_not(None), RefundEvent.action == "succeeded",
            ))))
            checks.append(result("native_refund_callback", "站内退款收到成功回调", received,
                                 "已找到退款成功回调" if received else "核对退款状态与回调记录"))
    return checks


def database_checks(args):
    head = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini"))).get_current_head()
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        migrated = MigrationContext.configure(db.connection()).get_current_heads() == (head,)
        checks = [result("schema", "数据库迁移", migrated, f"候选迁移版本 {head}")]
        if not migrated:
            return checks, None
        store = db.get(Store, args.store) if args.store else None
        scene = db.get(LiveSession, args.scene) if args.scene else None
        scoped = store is not None and scene is not None and scene.store_id == store.id
        checks.append(result("scope", "真实店铺与验收场次", scoped, "指定同一家店铺下的场次 UUID"))
        testers = get_settings().wechat_shop_pilot_test_consumer_ids
        usable = db.scalar(select(exists().where(User.id.in_(testers), User.is_active.is_(True), User.wechat_openid.is_not(None),
                                                 ~User.wechat_openid.startswith("dev:"))))
        checks.append(result("tester", "真实验收账号", bool(usable), "需至少一个已登录且获准预览的微信消费者账号"))
        if not scoped:
            return checks, None
        report = readiness(db, store, scene.id, args.day)
        exposure = exposure_for(db, scene)
        event = current_event(db)
        pilot_selected = event and event.state in ("preview", "open") and event.session_id == scene.id and exposure == event.exposure
        checks.append(result("preview", "当前灰度场次", bool(pilot_selected), "核对当前灰度登记和商品配置"))
        checks.extend({"id": "system_" + row["id"], "label": row["title"], "status": row["status"],
                       "detail": row["detail"]} for row in report["automatic"])
        checks.extend({"id": "manual_" + row["id"], "label": row["title"], "status": row["status"],
                       "detail": "按上线检查所选场次和记账日保存的人工结果"} for row in report["manual"])
        if pilot_selected and event.state == "preview":
            current_records = all(row["result"] and row["result"]["at"] >= event.recorded_at
                                  for row in report["manual"] if row["id"] in ("channels", "product_card"))
            checks.append(result("current_preview_records", "当前预览的验收记录", current_records,
                                 "使用当前预览重新核验视频号入口与商品卡"))
        checks.extend(sample_checks(db, args, scene, report["store"]["appid"]))
        return checks, exposure


def provider_check(credentials, exposure):
    if credentials is None or exposure is None:
        return result("provider", "小店官方接口只读核验", False, "先配置小店并核验所选场次商品")
    client = wechat_shop_client()
    try:
        client.verify(credentials)
        for item in exposure["products"]:
            verify_mapping(client, credentials, item["shop_product_id"], item["shop_sku_id"])
    except ShopAPIError as problem:
        return result("provider", "小店官方接口只读核验", False, ISSUE_LABELS.get(problem.reason, "小店接口读取失败"))
    return result("provider", "小店官方接口只读核验", True,
                  f"通过小店资料、商品列表和 {len(exposure['products'])} 组商品规格核验")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=UUID)
    parser.add_argument("--scene", type=UUID)
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--origin")
    parser.add_argument("--probe-wechat", action="store_true")
    parser.add_argument("--runtime-guard", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--shop-order")
    parser.add_argument("--shop-refund")
    parser.add_argument("--native-order", type=UUID)
    parser.add_argument("--native-refund")
    args = parser.parse_args()
    if os.environ.get("XIANLINJI_PREPROD_SIMULATED") == "1":
        parser.error("真实联调自检需要真实 API 运行环境")
    if args.runtime_guard:
        settings = get_settings()
        key = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
        configured = configured_shops()
        raw = settings.wechat_shop_credentials
        if (len(key) < 32 or settings.consumer_dev_auth_enabled or settings.affiliate_manual_payout_enabled
                or settings.affiliate_sandbox_payout_enabled):
            parser.error("核对真实联调签名及权限配置")
        if len(configured) > 1 or (not configured and raw and raw.get_secret_value().strip() not in ("", "{}")):
            parser.error("真实联调仅接受一份有效的小店授权配置")
        return 0
    if args.origin:
        args.origin = public_https(args.origin)
        if not args.origin:
            parser.error("--origin 需要公开的 HTTPS 服务根地址")
    if args.shop_refund and not (args.shop_order and args.day):
        parser.error("核对小店退款需要同时指定 --shop-order 和 --day")
    if args.native_refund and not args.native_order:
        parser.error("核对站内退款需要同时指定 --native-order")
    checks, credential, pay, refund = local_checks(args)
    try:
        database, exposure = database_checks(args)
    except (SQLAlchemyError, RedisError):
        database, exposure = [result("database", "数据库和巡检数据", False, "无法读取联调数据库或后台心跳")], None
    checks += database
    if args.origin:
        checks.extend(check_tls(args.origin, pay, refund, pay_capability()))
    if args.probe_wechat:
        checks.append(provider_check(credential, exposure))
    else:
        checks.append(result("provider", "小店官方接口只读核验", None, "凭据及试点范围就绪后执行 --probe-wechat"))
    state = "blocked" if any(row["status"] == "blocked" for row in checks) else "manual" if any(
        row["status"] == "manual" for row in checks) else "passed"
    print(json.dumps({"status": state, "checks": checks}, ensure_ascii=False, indent=2))
    return {"passed": 0, "blocked": 1, "manual": 2}[state]


if __name__ == "__main__":
    raise SystemExit(main())
