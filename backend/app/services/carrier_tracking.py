"""Read a configured carrier adapter without losing manual tracking on failures."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.after_sales import AfterSaleRequest, AfterSaleReturnEvent
from app.models.logistics import CarrierEvent
from app.models.order import MerchantOrder

TRACKING_INTERVAL = timedelta(minutes=5)


class CarrierUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=128)
    type: Literal["picked_up", "in_transit", "out_for_delivery", "delivery_attempted", "delivered"]
    description: str = Field(min_length=1, max_length=200)
    occurred_at: AwareDatetime


class CarrierReply(BaseModel):
    carrier: str
    tracking_number: str
    events: list[CarrierUpdate] = Field(max_length=100)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({row.id for row in self.events}) != len(self.events):
            raise ValueError("duplicate carrier event identifier")
        return self


def carrier_adapter():
    settings = get_settings()
    if not settings.carrier_tracking_url or not settings.carrier_tracking_token:
        return None
    url = urlsplit(settings.carrier_tracking_url)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment or url.query:
        return None
    return settings.carrier_tracking_url, settings.carrier_tracking_token.get_secret_value()


def read_carrier(adapter: tuple[str, str], carrier: str, number: str) -> CarrierReply:
    url, secret = adapter
    response = httpx.post(url, json={"carrier": carrier, "tracking_number": number},
                          headers={"Authorization": f"Bearer {secret}"}, timeout=4, follow_redirects=False)
    response.raise_for_status()
    return CarrierReply.model_validate(response.json())


def tracking_eligible(row: MerchantOrder) -> bool:
    return bool(row.status in ("shipped", "completed") and row.shipping_tracking
                and row.shipping_carrier and row.shipping_carrier != "商家配送")


def refresh_carrier(db: Session, row: MerchantOrder) -> str:
    adapter = carrier_adapter()
    if not adapter or not tracking_eligible(row):
        return "manual"
    now = datetime.now(timezone.utc)
    if row.tracking_checked_at and row.tracking_checked_at > now - TRACKING_INTERVAL:
        return "recent"
    child_id = row.id
    carrier = row.shipping_provider_code or row.shipping_carrier
    number = row.shipping_tracking
    row.tracking_checked_at = now
    db.commit()  # release package locks while waiting on the adapter
    try:
        reply = read_carrier(adapter, carrier, number)
    except (httpx.HTTPError, ValidationError, ValueError):
        return "unavailable"
    if reply.carrier != carrier or reply.tracking_number != number:
        return "unavailable"
    current = db.scalar(select(MerchantOrder).where(MerchantOrder.id == child_id).with_for_update()
                        .execution_options(populate_existing=True))
    if (current is None or (current.shipping_provider_code or current.shipping_carrier) != carrier
            or current.shipping_tracking != number or not tracking_eligible(current)):
        return "manual"
    earliest = current.shipped_at - timedelta(days=1) if current.shipped_at else now - timedelta(days=180)
    events = [entry for entry in reply.events if earliest <= entry.occurred_at <= now + timedelta(minutes=5)]
    if events:
        db.execute(insert(CarrierEvent).values([{
            "merchant_order_id": current.id, "provider_event_id": entry.id, "event_type": entry.type,
            "description": entry.description, "occurred_at": entry.occurred_at,
        } for entry in events]).on_conflict_do_nothing(constraint="uq_carrier_package_event"))
    days = get_settings().shipping_auto_receipt_days
    if days and current.status == "shipped" and current.receipt_due_at is None:
        delivered = db.scalar(select(CarrierEvent.occurred_at).where(
            CarrierEvent.merchant_order_id == current.id, CarrierEvent.event_type == "delivered",
        ).order_by(CarrierEvent.occurred_at.desc()).limit(1))
        if delivered:
            current.receipt_due_at = max(now, delivered) + timedelta(days=days)
    db.commit()
    return "updated"


def return_tracking_eligible(ticket: AfterSaleRequest) -> bool:
    return bool(
        ticket.kind == "return_refund"
        and ticket.status in ("return_in_transit", "return_received", "approved_pending_refund")
        and ticket.return_carrier
        and ticket.return_tracking_number
    )


def refresh_return_carrier(db: Session, ticket: AfterSaleRequest) -> str:
    adapter = carrier_adapter()
    if not adapter or not return_tracking_eligible(ticket):
        return "manual"
    now = datetime.now(timezone.utc)
    if ticket.return_tracking_checked_at and ticket.return_tracking_checked_at > now - TRACKING_INTERVAL:
        return "recent"
    ticket_id = ticket.id
    carrier = ticket.return_carrier
    number = ticket.return_tracking_number
    ticket.return_tracking_checked_at = now
    db.commit()
    try:
        reply = read_carrier(adapter, carrier, number)
    except (httpx.HTTPError, ValidationError, ValueError):
        return "unavailable"
    if reply.carrier != carrier or reply.tracking_number != number:
        return "unavailable"
    current = db.scalar(select(AfterSaleRequest).where(AfterSaleRequest.id == ticket_id)
                        .with_for_update().execution_options(populate_existing=True))
    if (current is None or current.return_carrier != carrier
            or current.return_tracking_number != number or not return_tracking_eligible(current)):
        return "manual"
    earliest = current.created_at - timedelta(days=1) if current.created_at else now - timedelta(days=180)
    events = [entry for entry in reply.events if earliest <= entry.occurred_at <= now + timedelta(minutes=5)]
    if events:
        db.execute(insert(AfterSaleReturnEvent).values([{
            "request_id": current.id, "provider_event_id": entry.id, "event_type": entry.type,
            "description": entry.description, "occurred_at": entry.occurred_at,
        } for entry in events]).on_conflict_do_nothing(constraint="uq_after_sale_return_event"))
    db.commit()
    return "updated"
