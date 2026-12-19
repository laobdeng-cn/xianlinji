"""Public live-session visibility gate (keeps native/self-hosted/CDN live rooms visible)."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.live import LiveSession, LiveSessionProduct, WechatShopConnection, WechatShopProductBinding
from app.models.product import Product
from app.models.wechat_shop_pilot import WechatShopPilotEvent as Event
from app.services.live import PUBLIC_STATUSES, public_session_products
from app.services.wechat_shop_connection import connection_view, mapping_status


def current_event(db: Session) -> Event | None:
    return db.scalar(select(Event).order_by(Event.revision.desc()).limit(1))


def exposure_for(db: Session, scene: LiveSession | None) -> dict | None:
    if not scene or scene.status not in PUBLIC_STATUSES or not scene.wechat_finder_id:
        return None
    saved = db.get(WechatShopConnection, scene.store_id)
    if not saved or connection_view(scene.store_id, saved)["status"] != "connected":
        return None
    mounted = list(
        db.scalars(
            select(LiveSessionProduct.product_id)
            .where(LiveSessionProduct.session_id == scene.id)
            .order_by(LiveSessionProduct.position)
        )
    )
    visible = set(db.scalars(public_session_products(select(Product.id), scene.id)))
    bindings = list(
        db.scalars(
            select(WechatShopProductBinding)
            .where(WechatShopProductBinding.product_id.in_(mounted))
            .order_by(WechatShopProductBinding.product_id)
        )
    ) if mounted else []
    if not mounted or set(mounted) != visible or len(bindings) != len(mounted):
        return None
    if any(mapping_status(row, saved, "connected") != "verified" for row in bindings):
        return None
    return {
        "finder_id": scene.wechat_finder_id,
        "feed_id": scene.wechat_feed_id,
        "nonce_id": scene.wechat_nonce_id,
        "appid": saved.appid,
        "products": [
            {
                "product_id": str(row.product_id),
                "shop_product_id": row.shop_product_id,
                "shop_sku_id": row.shop_sku_id,
            }
            for row in bindings
        ],
    }


def eligible_scene(db: Session, event: Event | None) -> UUID | None:
    if not event or not event.session_id or event.state == "paused":
        return None
    scene = db.get(LiveSession, event.session_id)
    if not scene or scene.store_id != event.store_id or exposure_for(db, scene) != event.exposure:
        return None
    return scene.id


def public_gate(db: Session):
    event = current_event(db)
    approved = eligible_scene(db, event) if event and event.state == "open" else None
    previously_managed = select(Event.revision).where(Event.session_id == LiveSession.id).correlate(LiveSession).exists()
    native = LiveSession.wechat_finder_id.is_(None) & ~previously_managed
    return (or_(native, LiveSession.id == approved) if approved else native), approved


def preview_scene(db: Session, scene_id: UUID, consumer_id: UUID) -> bool:
    if consumer_id not in get_settings().wechat_shop_pilot_test_consumer_ids:
        return False
    event = current_event(db)
    return bool(event and event.session_id == scene_id and eligible_scene(db, event) == scene_id)
