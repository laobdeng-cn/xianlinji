"""WeChat Shop incident queue and platform case history."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from app.api.v1.routes.wechat_shop_trade import MERCHANT, PLATFORM, Admin, Db, Limit, MerchantAuth, Offset, scoped
from app.models.store import Store
from app.models.user import User
from app.models.wechat_shop_alert import WechatShopAlert as Alert, WechatShopAlertEvent as Event
from app.services.live import utc_now
from app.services.wechat_shop_alerts import add_event, monitor_heartbeat

router = APIRouter(tags=["微信小店异常告警"])
PATH = "/operations/alerts"
Kind = Literal["connection", "trade", "worker", "period"]
Status = Literal["active", "recovered", "inactive", "all"]
Search = Annotated[str, Query(max_length=80)]


class AlertAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["claim", "note", "release"]
    revision: Annotated[int, Field(ge=1)]
    note: Annotated[str, Field(max_length=500)] = ""

    @model_validator(mode="after")
    def require_note(self):
        if self.action == "note" and not self.note:
            raise ValueError("请填写处理进展")
        return self


def allowed_actions(alert, actor_id):
    if actor_id is None or alert.ended_at is not None:
        return []
    if alert.owner_id is None:
        return ["claim"]
    return ["note", "release"] if actor_id == alert.owner_id else []


def affected_periods(alert):
    return [{"id": key, "day": value["day"]} for key, value in
            sorted(alert.evidence.get("periods", {}).items(), key=lambda pair: pair[1]["day"], reverse=True)]


def alert_view(alert, name, owner=None):
    days = affected_periods(alert)
    return {
        "id": alert.id, "store_id": alert.store_id, "store_name": name, "shop_appid": alert.shop_appid,
        "kind": alert.kind, "subject": alert.subject, "reason": alert.reason, "status": alert.status,
        "opened_at": alert.opened_at, "last_failure_at": alert.last_failure_at, "ended_at": alert.ended_at,
        "period": days[0] if days else None, "period_count": len(days), "owner": owner,
    }


def alert_query(merchant_id=None):
    return scoped(select(Alert, Store.name).join(Store, Alert.store_id == Store.id), merchant_id)


def alert_list(db, merchant_id, store_id, kind, status, search, limit, offset):
    query = alert_query(merchant_id)
    if store_id is not None:
        query = query.where(Alert.store_id == store_id)
    if kind is not None:
        query = query.where(Alert.kind == kind)
    if search.strip():
        query = query.where(Store.name.icontains(search.strip(), autoescape=True))
    if status == "active":
        query = query.where(Alert.ended_at.is_(None))
    elif status != "all":
        query = query.where(Alert.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page = query.order_by((Alert.ended_at.is_not(None)), Alert.last_failure_at.desc(), Alert.id).limit(limit).offset(offset)
    if merchant_id is None:
        rows = db.execute(page.add_columns(User.nickname).outerjoin(User, Alert.owner_id == User.id))
    else:
        rows = db.execute(page)
    return {"items": [alert_view(*row) for row in rows], "total": total, "monitor_at": monitor_heartbeat()}


def get_alert(db, alert_id, merchant_id=None, *, lock=False):
    query = alert_query(merchant_id).where(Alert.id == alert_id)
    row = db.execute(query.with_for_update(of=Alert) if lock else query).one_or_none()
    if row is None:
        raise HTTPException(404, "微信小店告警不存在")
    return row


def alert_detail(db, alert_id, merchant_id=None, *, actor_id=None, limit=20, offset=0):
    alert, name = get_alert(db, alert_id, merchant_id)
    owner = db.get(User, alert.owner_id) if actor_id and alert.owner_id else None
    if actor_id:
        history = select(Event, User.nickname).outerjoin(User, Event.actor_id == User.id).where(Event.alert_id == alert.id)
    else:
        # Merchants see system changes and handling transitions. Platform progress notes are private.
        history = select(Event).where(Event.alert_id == alert.id, Event.action != "note")
    total = db.scalar(select(func.count()).select_from(history.subquery()))
    events = [
        {"revision": event.revision, "action": event.action, "reason": event.reason, "created_at": event.created_at,
         **({"note": event.note, "actor": actor[0]} if actor_id else {})}
        for event, *actor in db.execute(history.order_by(Event.revision.desc()).limit(limit).offset(offset))
    ]
    return {
        **alert_view(alert, name, owner.nickname if owner else None), "allowed_actions": allowed_actions(alert, actor_id),
        "revision": alert.revision, "affected_periods": affected_periods(alert), "events": events, "event_total": total,
    }


@router.get(MERCHANT + PATH)
def merchant_alerts(db: Db, auth: MerchantAuth, store_id: UUID | None = None, kind: Kind | None = None,
                    status: Status = "active", q: Search = "", limit: Limit = 20, offset: Offset = 0):
    return alert_list(db, auth.merchant.id, store_id, kind, status, q, limit, offset)


@router.get(PLATFORM + PATH)
def platform_alerts(db: Db, admin: Admin, store_id: UUID | None = None, kind: Kind | None = None,
                    status: Status = "active", q: Search = "", limit: Limit = 20, offset: Offset = 0):
    return alert_list(db, None, store_id, kind, status, q, limit, offset)


@router.get(MERCHANT + PATH + "/{alert_id}")
def merchant_alert(alert_id: UUID, db: Db, auth: MerchantAuth, limit: Limit = 20, offset: Offset = 0):
    return alert_detail(db, alert_id, auth.merchant.id, limit=limit, offset=offset)


@router.get(PLATFORM + PATH + "/{alert_id}")
def platform_alert(alert_id: UUID, db: Db, admin: Admin, limit: Limit = 20, offset: Offset = 0):
    return alert_detail(db, alert_id, actor_id=admin.id, limit=limit, offset=offset)


@router.post(PLATFORM + PATH + "/{alert_id}/action")
def platform_alert_action(alert_id: UUID, payload: AlertAction, db: Db, admin: Admin):
    actor_id = admin.id
    alert, _ = get_alert(db, alert_id, lock=True)
    if alert.revision != payload.revision or payload.action not in allowed_actions(alert, actor_id):
        raise HTTPException(409, "告警状态或处理人已变化，请刷新后重试")
    if payload.action == "claim":
        alert.owner_id, alert.status = actor_id, "handling"
    elif payload.action == "release":
        alert.owner_id, alert.status = None, "open"
    add_event(db, alert, payload.action, utc_now(), actor_id=actor_id, note=payload.note or None)
    db.commit()
    return alert_detail(db, alert_id, actor_id=actor_id)
