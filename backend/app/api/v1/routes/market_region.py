"""Unified regional search and platform-maintained storefront content."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.routes.live import public_gate, public_rows, summary
from app.core.security import get_current_platform_admin
from app.db.session import get_db
from app.models.category import Category
from app.models.live import LiveSession
from app.models.market_region import MarketRegion
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.schemas.catalog import ProductOut, StoreOut
from app.services.catalog import product_catalog, public_product_conditions, public_store_conditions
from app.services.market_region import RegionQuery, available_in_region

router = APIRouter(tags=["区域可售与搜索"])
Db = Annotated[Session, Depends(get_db)]
Region = Annotated[RegionQuery, Depends()]
Admin = Annotated[User, Depends(get_current_platform_admin)]
PLATFORM = "/platform/market-regions"
CATALOG = "/catalog"


class RegionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    province: str = Field(min_length=2,max_length=40)
    city: str = Field(min_length=2,max_length=40)
    district: str = Field(min_length=2,max_length=40)
    banner_title: str | None = Field(default=None,max_length=32)
    banner_subtitle: str | None = Field(default=None,max_length=50)
    category_ids: list[UUID] = Field(default_factory=list,max_length=10)
    enabled: bool = True


def region_view(row):
    return {"code":row.code,"province":row.province,"city":row.city,"district":row.district,"banner_title":row.banner_title,
            "banner_subtitle":row.banner_subtitle,"category_ids":row.category_ids,"enabled":row.enabled}


@router.get(CATALOG + "/regions")
def directory(db: Db, offset: int = Query(0,ge=0)):
    rows = db.scalars(select(MarketRegion).where(MarketRegion.enabled.is_(True)).order_by(MarketRegion.code).offset(offset).limit(101)).all()
    return {"items":[region_view(row) for row in rows[:100]],"has_more":len(rows) > 100}


@router.get(CATALOG + "/regional-home")
def region_home(db: Db, region: Region, response: Response):
    response.headers["Cache-Control"] = "no-store"
    names = region.resolve(db)
    if not names:
        return {"content":None}
    row = db.scalar(select(MarketRegion).where(MarketRegion.province == names[0],MarketRegion.city == names[1],
                      MarketRegion.district == names[2],MarketRegion.enabled.is_(True)))
    return {"content":region_view(row) if row else None}


@router.get(CATALOG + "/search")
def search(db: Db, region: Region, response: Response, kind: Literal["product","store","live"],
           q: str = Query(default="",max_length=80), category_id: UUID | None = None,
           sort: Literal["price_asc","price_desc"] | None = None, in_stock: bool = False, discounted: bool = False,
           min_price: Decimal | None = Query(default=None,ge=0,le=100_000_000), max_price: Decimal | None = Query(default=None,ge=0,le=100_000_000),
           live_status: Literal["live","scheduled"] | None = None, local_origin: bool = False,
           limit: int = Query(20,ge=1,le=50), offset: int = Query(0,ge=0)):
    response.headers["Cache-Control"] = "no-store"
    q = q.strip()
    available = available_in_region(db,region)
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422,"最低价不能高于最高价")
    if kind == "product":
        stmt = product_catalog(select(Product)).where(*public_product_conditions(),available)
        if q:
            stmt = stmt.where(or_(Product.name.icontains(q,autoescape=True),Product.origin_place.icontains(q,autoescape=True)))
        for enabled, condition in ((category_id is not None,Product.category_id == category_id),
            (in_stock,Product.stock_quantity > 0),(discounted,Product.list_price > Product.price)):
            if enabled:
                stmt = stmt.where(condition)
        if min_price is not None:
            stmt = stmt.where(Product.price >= min_price)
        if max_price is not None:
            stmt = stmt.where(Product.price <= max_price)
        ordering = [Product.created_at.desc(),Product.id]
        if sort:
            ordering.insert(0,Product.price.asc() if sort == "price_asc" else Product.price.desc())
        convert = lambda row: ProductOut.model_validate(row[0]).model_dump(mode="json")
    elif kind == "store":
        stmt = select(Store).join(Merchant).where(*public_store_conditions(),available)
        if q:
            stmt = stmt.where(Store.name.icontains(q,autoescape=True))
        names = region.resolve(db) if local_origin else None
        if names:
            stmt = stmt.where(Store.province == names[0],Store.city == names[1],Store.district == names[2])
        ordering = [Store.name,Store.id]
        convert = lambda row: StoreOut.model_validate(row[0]).model_dump(mode="json")
    else:
        gate,_ = public_gate(db)
        stmt = public_rows().where(gate,available,LiveSession.status.in_((live_status,) if live_status else ("live","scheduled")))
        if q:
            stmt = stmt.where(or_(LiveSession.title.icontains(q,autoescape=True),LiveSession.description.icontains(q,autoescape=True),
                                  Store.name.icontains(q,autoescape=True)))
        ordering = [case((LiveSession.status == "live",0),else_=1),
                    case((LiveSession.status == "live",LiveSession.started_at),else_=LiveSession.scheduled_at),LiveSession.id]
        convert = lambda row: summary(*row)
    rows = db.execute(stmt.order_by(*ordering).offset(offset).limit(limit+1)).all()
    return {"items":[convert(row) for row in rows[:limit]],"next":offset+limit if len(rows)>limit else None}


@router.get(PLATFORM)
def list_regions(db: Db, admin: Admin, offset: int = Query(0,ge=0)):
    rows = db.scalars(select(MarketRegion).order_by(MarketRegion.code).offset(offset).limit(51)).all()
    return {"items":[region_view(row) for row in rows[:50]],"has_more":len(rows)>50}


@router.put(PLATFORM + "/{code}")
def save_region(code: str, payload: RegionIn, db: Db, admin: Admin):
    if not code.isascii() or not code.isdecimal() or not 6 <= len(code) <= 12:
        raise HTTPException(422,"请填写有效的地区编码")
    data = payload.model_dump(mode="json")
    if payload.category_ids:
        found = set(db.scalars(select(Category.id).where(Category.id.in_(payload.category_ids),Category.is_active.is_(True))))
        if found != set(payload.category_ids):
            raise HTTPException(422,"部分运营频道已停用")
    row = db.get(MarketRegion,code,with_for_update=True)
    if not row:
        row = MarketRegion(code=code)
        db.add(row)
    for field,value in data.items():
        setattr(row,field,value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,"同一地区已关联其他编码") from exc
    return region_view(row)
