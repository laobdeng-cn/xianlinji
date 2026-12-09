"""Store listing availability follows the same delivery rule as checkout."""

from typing import Annotated

from fastapi import HTTPException, Query
from sqlalchemy import cast, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.models.delivery import DeliveryRule
from app.models.market_region import MarketRegion
from app.models.store import Store

RegionName = Annotated[str | None, Query(max_length=40)]


class RegionQuery:
    def __init__(self, region_code: Annotated[str | None, Query(pattern=r"^[0-9]{6,12}$")] = None,
                 region_province: RegionName = None, region_city: RegionName = None, region_district: RegionName = None):
        self.code = region_code
        self.names = tuple(value.strip() if value else "" for value in (region_province,region_city,region_district))
        if any(self.names) and not all(self.names):
            raise HTTPException(422,"请选择完整浏览地区")

    def resolve(self, db: Session):
        names = self.names if all(self.names) else None
        if self.code:
            row = db.get(MarketRegion,self.code)
            if not row or not row.enabled:
                raise HTTPException(404,"浏览地区已停用")
            actual = (row.province,row.city,row.district)
            if names and names != actual:
                raise HTTPException(422,"浏览地区编码和名称不一致")
            return actual
        return names


def available_in_region(db: Session, query: RegionQuery):
    region = query.resolve(db)
    if not region:
        return true()
    province,city,district = region
    rule = select(DeliveryRule.store_id).where(DeliveryRule.store_id == Store.id).correlate(Store)
    matches = rule.where(DeliveryRule.enabled.is_(True), DeliveryRule.province == province,
                         DeliveryRule.city == city, cast(DeliveryRule.districts,JSONB).contains([district]))
    return or_(~rule.exists(),matches.exists())
