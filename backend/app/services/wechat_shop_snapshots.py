"""Normalize only the trade fields used by the read-only workbench."""

import re
from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.live import WechatShopProductBinding
from app.models.product import Product
from app.models.wechat_shop_trade import WechatShopOrder, WechatShopRefund
from app.services.live import utc_now
from app.services.wechat_shop import FINDER_PATTERN, ID_PATTERN, LIVE_ID_PATTERN, ShopAPIError
from app.services.wechat_shop_period_dirty import mark_period_flows
from app.services.wechat_shop_settlement_queue import enqueue_order

REFUND_SUCCESSES = {"MERCHANT_REFUND_SUCCESS", "MERCHANT_RETURN_SUCCESS"}


def epoch(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, tz=timezone.utc) if value is not None else None


def integer(value, *, optional=False, maximum=2**63 - 1) -> int | None:
    if value is None and optional:
        return None
    if type(value) is not int or not 0 <= value <= maximum:
        raise ShopAPIError("invalid_response")
    return value


def timestamp(value, *, optional=False) -> datetime | None:
    number = integer(value, optional=optional, maximum=253402300799)
    if not number:
        if optional:
            return None
        raise ShopAPIError("invalid_response")
    return epoch(number)


def identifier(value, *, optional=False) -> str | None:
    if optional and (value is None or value == "" or value == "0" or (type(value) is int and value == 0)):
        return None
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(ID_PATTERN, value):
        raise ShopAPIError("invalid_response")
    return value


def object_fields(value) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ShopAPIError("invalid_response")
    return value


def source_id(value, pattern: str) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else None


def normalize_order(raw: dict) -> dict:
    detail = object_fields(raw.get("order_detail"))
    prices, payment = object_fields(detail.get("price_info")), object_fields(detail.get("pay_info"))
    source = detail.get("ext_info")
    source = source if isinstance(source, dict) else {}
    scene = source.get("order_scene")
    paid_at = timestamp(payment.get("pay_time"), optional=True)
    transaction = payment.get("transaction_id")
    status = integer(raw.get("status"), maximum=2**31 - 1)
    source_items = detail.get("product_infos")
    if not isinstance(source_items, list):
        raise ShopAPIError("invalid_response")
    items = []
    for line in source_items:
        line = object_fields(line)
        title = line.get("title")
        attrs = line.get("sku_attrs")
        label = " / ".join(item["attr_value"] for item in attrs
                           if isinstance(item, dict) and isinstance(item.get("attr_value"), str)) if isinstance(attrs, list) else ""
        items.append({
            "product_id": identifier(line.get("product_id")),
            "sku_id": identifier(line.get("sku_id"), optional=True),
            "title": title[:250] if isinstance(title, str) else "",
            "sku_label": label[:250],
            "quantity": integer(line.get("sku_cnt"), maximum=2**31 - 1),
            "unit_price_cents": integer(line.get("sale_price"), optional=True),
            "refunded_quantity": integer(line.get("finish_aftersale_sku_cnt"), optional=True, maximum=2**31 - 1),
        })
    return {
        "order_id": identifier(raw.get("order_id")),
        "status": status,
        "wechat_created_at": timestamp(raw.get("create_time")),
        "wechat_updated_at": timestamp(raw.get("update_time")),
        "order_amount_cents": integer(prices.get("order_price"), optional=True),
        "freight_cents": integer(prices.get("freight"), optional=True),
        "paid_at": paid_at,
        "cash_paid": bool(paid_at and isinstance(transaction, str) and transaction.strip() and status not in (10, 250)),
        "source_scene": scene if type(scene) is int and 0 <= scene <= 2**31 - 1 else None,
        "source_finder_id": source_id(source.get("finder_id"), FINDER_PATTERN),
        "source_live_id": source_id(source.get("live_id"), LIVE_ID_PATTERN),
        "items": items,
    }


def normalize_refund(raw: dict) -> dict:
    product, refund = object_fields(raw.get("product_info")), object_fields(raw.get("refund_info"))
    status, refund_type = raw.get("status"), raw.get("type")
    if not isinstance(status, str) or not re.fullmatch(r"[A-Z0-9_]{1,80}", status):
        raise ShopAPIError("invalid_response")
    if refund_type is not None and (not isinstance(refund_type, str) or not re.fullmatch(r"[A-Z0-9_]{1,40}", refund_type)):
        raise ShopAPIError("invalid_response")
    return {
        "refund_id": identifier(raw.get("after_sale_order_id")),
        "order_id": identifier(raw.get("order_id")),
        "status": status,
        "refund_type": refund_type,
        "amount_cents": integer(refund.get("amount"), optional=True),
        "product_id": identifier(product.get("product_id"), optional=True),
        "sku_id": identifier(product.get("sku_id"), optional=True),
        "quantity": integer(product.get("count"), optional=True, maximum=2**31 - 1),
        "wechat_created_at": timestamp(raw.get("create_time")),
        "wechat_updated_at": timestamp(raw.get("update_time")),
    }


def verified_mappings(db: Session, store_id: UUID, appid: str, generation: UUID, product_ids: set[str]) -> dict:
    binding = WechatShopProductBinding
    rows = db.execute(select(binding.shop_product_id, binding.shop_sku_id, binding.product_id)
                      .join(Product, Product.id == binding.product_id)
                      .where(Product.store_id == store_id, Product.deleted_at.is_(None), binding.shop_appid == appid,
                             binding.verification_status == "verified", binding.verification_generation == generation,
                             binding.shop_product_id.in_(product_ids))).all() if product_ids else []
    matches = defaultdict(set)
    for shop_product, shop_sku, product in rows:
        matches[(shop_product, shop_sku)].add(str(product))
    return matches


def mapped_product(mappings: dict, product: str, sku: str | None) -> str | None:
    matches = mappings.get((product, sku)) or mappings.get((product, None), set())
    return next(iter(matches)) if len(matches) == 1 else None


def historical_matches(order: WechatShopOrder | None) -> dict:
    matches = defaultdict(set)
    for line in order.items if order else ():
        if line.get("local_product_id"):
            matches[(line["product_id"], line["sku_id"])].add(line["local_product_id"])
    return {key: next(iter(values)) for key, values in matches.items() if len(values) == 1}


def save_orders(db: Session, store_id: UUID, appid: str, generation: UUID, snapshots: list[dict]) -> None:
    source = WechatShopOrder
    now = utc_now()
    changed_orders = set()
    mappings = verified_mappings(db, store_id, appid, generation,
                                 {line["product_id"] for order in snapshots for line in order["items"]})
    for snapshot in snapshots:
        row = db.scalar(select(source).where(source.store_id == store_id, source.shop_appid == appid,
                                             source.order_id == snapshot["order_id"]))
        if row is not None and row.wechat_updated_at > snapshot["wechat_updated_at"]:
            continue
        changed = row is None or any(getattr(row, field) != snapshot[field] for field in (
            "cash_paid", "paid_at", "order_amount_cents", "wechat_updated_at",
        ))
        prior = historical_matches(row)
        if row is None:
            row = source(store_id=store_id, shop_appid=appid)
            db.add(row)
        for line in snapshot["items"]:
            key = (line["product_id"], line["sku_id"])
            line["local_product_id"] = prior.get(key) or mapped_product(mappings, *key)
        for key, value in snapshot.items():
            setattr(row, key, value)
        row.unmatched_items = sum(line["local_product_id"] is None for line in row.items)
        if changed:
            changed_orders.add(row.order_id)
            if row.cash_paid:
                db.flush()
                enqueue_order(db, row, now)
    mark_period_flows(db, store_id, appid, orders=changed_orders)


def save_refunds(db: Session, store_id: UUID, appid: str, generation: UUID, snapshots: list[dict]) -> None:
    source = WechatShopRefund
    changed_orders = set()
    changed_refunds = set()
    mappings = verified_mappings(db, store_id, appid, generation,
                                 {row["product_id"] for row in snapshots if row["product_id"]})
    for snapshot in snapshots:
        row = db.scalar(select(source).where(source.store_id == store_id, source.shop_appid == appid,
                                             source.refund_id == snapshot["refund_id"]))
        if row is not None and row.wechat_updated_at > snapshot["wechat_updated_at"]:
            continue
        if row is None or any(getattr(row, field) != snapshot[field] for field in (
            "order_id", "status", "amount_cents", "wechat_updated_at",
        )):
            changed_orders.add(snapshot["order_id"])
            changed_refunds.add(snapshot["refund_id"])
            if row is not None:
                changed_orders.add(row.order_id)
        if row is None:
            row = source(store_id=store_id, shop_appid=appid)
            db.add(row)
        if snapshot["product_id"] and (
            row.local_product_id is None or (row.product_id, row.sku_id, row.order_id) != (
                snapshot["product_id"], snapshot["sku_id"], snapshot["order_id"],
            )
        ):
            order = db.scalar(select(WechatShopOrder).where(
                WechatShopOrder.store_id == store_id, WechatShopOrder.shop_appid == appid,
                WechatShopOrder.order_id == snapshot["order_id"],
            ))
            key = (snapshot["product_id"], snapshot["sku_id"])
            matched = historical_matches(order).get(key)
            if matched and db.get(Product, UUID(matched)) is None:
                matched = None
            matched = matched or mapped_product(mappings, *key)
            row.local_product_id = UUID(matched) if matched else None
        elif not snapshot["product_id"]:
            row.local_product_id = None
        for key, value in snapshot.items():
            setattr(row, key, value)
    if changed_orders:
        order = WechatShopOrder
        now = utc_now()
        for row in db.scalars(select(order).where(order.store_id == store_id, order.shop_appid == appid,
                                                  order.order_id.in_(changed_orders), order.cash_paid.is_(True))):
            enqueue_order(db, row, now)
    mark_period_flows(db, store_id, appid, orders=changed_orders, refunds=changed_refunds)
