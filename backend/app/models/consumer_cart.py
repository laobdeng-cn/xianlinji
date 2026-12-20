from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConsumerCartLine(Base):
    __tablename__ = "consumer_cart_lines"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_consumer_cart_quantity"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    spec_key: Mapped[str] = mapped_column(String(36), primary_key=True, default="", server_default="")
    spec_id: Mapped[UUID | None] = mapped_column(nullable=True)
    label: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[int] = mapped_column()
    selected: Mapped[bool] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ConsumerCartMerge(Base):
    __tablename__ = "consumer_cart_merges"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
