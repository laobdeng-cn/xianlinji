"""Public active platform-wide categories."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.category import Category
from app.schemas.catalog import CategoryOut


router = APIRouter(prefix="/categories", tags=["商品分类"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[CategoryOut])
def list_categories(db: DbSession):
    stmt = (
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.name, Category.id)
    )
    return db.scalars(stmt).all()
