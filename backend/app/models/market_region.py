from sqlalchemy import Boolean, String, UniqueConstraint, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MarketRegion(Base):
    __tablename__ = "market_regions"
    __table_args__ = (UniqueConstraint("province","city","district",name="uq_market_region_names"),)
    code: Mapped[str] = mapped_column(String(12),primary_key=True)
    province: Mapped[str] = mapped_column(String(40))
    city: Mapped[str] = mapped_column(String(40))
    district: Mapped[str] = mapped_column(String(40))
    banner_title: Mapped[str | None] = mapped_column(String(32))
    banner_subtitle: Mapped[str | None] = mapped_column(String(50))
    category_ids: Mapped[list[str]] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(Boolean,server_default=true())
