"""Scoped merchant and platform access to the WeChat Shop operations workbench."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app.api.v1.routes.wechat_shop_trade import MERCHANT, PLATFORM, Admin, Db, Limit, MerchantAuth, Offset
from app.services.wechat_shop_operations import live_data_status, shop_operations
from app.services.wechat_shop_pilot import PilotAction, decide, workbench
from app.services.wechat_shop_readiness import ManualKind, get_store, readiness, record_manual, store_list

router = APIRouter(tags=["微信小店试运营"])
PATH = "/operations"
NameQuery = Annotated[str, Query(max_length=80)]
CHECK = PATH + "/readiness"
PILOT = PATH + "/pilot"


class ManualResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: ManualKind
    status: Literal["passed", "blocked", "manual"]
    scope: Annotated[str, Field(min_length=1, max_length=100)]
    expected_id: UUID | None = None
    note: Annotated[str, Field(min_length=1, max_length=500)]


class PilotDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: PilotAction
    revision: Annotated[int, Field(ge=0)]
    note: Annotated[str, Field(min_length=1, max_length=500)]
    store_id: UUID | None = None
    session_id: UUID | None = None
    day: date | None = None


def repeatable_read(db):
    # Authentication already opened a transaction. The shop health checks share a fresh read snapshot.
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


@router.get(PLATFORM + PILOT)
def platform_pilot(db: Db, admin: Admin):
    repeatable_read(db)
    return workbench(db)


@router.post(PLATFORM + PILOT, status_code=204)
def platform_pilot_decision(payload: PilotDecisionIn, db: Db, admin: Admin):
    decide(db, payload.action, payload.revision, payload.note, admin.id,
           store_id=payload.store_id, session_id=payload.session_id, day=payload.day)
    return Response(status_code=204)


@router.get(MERCHANT + PATH)
def merchant_operations(db: Db, auth: MerchantAuth, store_id: UUID | None = None, issues_only: bool = False,
                        q: NameQuery = "", limit: Limit = 20, offset: Offset = 0):
    merchant_id = auth.merchant.id
    repeatable_read(db)
    return shop_operations(db, merchant_id, store_id, q.strip(), issues_only, limit, offset)


@router.get(PLATFORM + PATH)
def platform_operations(db: Db, admin: Admin, store_id: UUID | None = None, issues_only: bool = False,
                        q: NameQuery = "", limit: Limit = 20, offset: Offset = 0):
    repeatable_read(db)
    return shop_operations(db, None, store_id, q.strip(), issues_only, limit, offset)


@router.get(MERCHANT + CHECK + "/stores")
def merchant_readiness_stores(db: Db, auth: MerchantAuth):
    return store_list(db, auth.merchant.id)


@router.get(PLATFORM + CHECK + "/stores")
def platform_readiness_stores(db: Db, admin: Admin):
    return store_list(db, None)


@router.get(MERCHANT + CHECK + "/{store_id}")
def merchant_readiness(store_id: UUID, db: Db, auth: MerchantAuth, session_id: UUID | None = None, day: date | None = None):
    merchant_id = auth.merchant.id
    repeatable_read(db)
    return readiness(db, get_store(db, store_id, merchant_id), session_id, day)


@router.get(PLATFORM + CHECK + "/{store_id}")
def platform_readiness(store_id: UUID, db: Db, admin: Admin, session_id: UUID | None = None, day: date | None = None):
    repeatable_read(db)
    return readiness(db, get_store(db, store_id, None), session_id, day)


def save_readiness(db, store, payload, actor_id, session_id, day):
    record_manual(db, store, payload.kind, payload.status, payload.scope, payload.expected_id,
                  payload.note, actor_id, session_id, day)
    return Response(status_code=204)


@router.put(MERCHANT + CHECK + "/{store_id}/manual", status_code=204)
def merchant_readiness_manual(store_id: UUID, db: Db, auth: MerchantAuth, payload: ManualResultIn,
                              session_id: UUID | None = None, day: date | None = None):
    return save_readiness(db, get_store(db, store_id, auth.merchant.id, lock=True), payload, auth.user.id, session_id, day)


@router.put(PLATFORM + CHECK + "/{store_id}/manual", status_code=204)
def platform_readiness_manual(store_id: UUID, db: Db, admin: Admin, payload: ManualResultIn,
                              session_id: UUID | None = None, day: date | None = None):
    return save_readiness(db, get_store(db, store_id, None, lock=True), payload, admin.id, session_id, day)


def report_status(db, session_id, merchant_id=None):
    repeatable_read(db)
    status = live_data_status(db, session_id, merchant_id)
    if status is None:
        raise HTTPException(404, "直播场次不存在")
    return status


@router.get(MERCHANT + PATH + "/live/{session_id}")
def merchant_live_status(session_id: UUID, db: Db, auth: MerchantAuth):
    return report_status(db, session_id, auth.merchant.id)


@router.get(PLATFORM + PATH + "/live/{session_id}")
def platform_live_status(session_id: UUID, db: Db, admin: Admin):
    return report_status(db, session_id)
