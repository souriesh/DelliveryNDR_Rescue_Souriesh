"""TMS response shapes, as recorded in docs/tms-api-notes.md.

Fields holding customer data use repr=False so they cannot leak through logs.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Slot(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


class TestNDR(BaseModel):
    ndr_id: str


class NDRPage(BaseModel):
    # Records stay raw here: ingestion validates them one by one, so a single
    # bad record cannot reject the whole page.
    data: list[Any] = Field(repr=False)
    page: int = Field(strict=True, ge=1)
    total: int = Field(strict=True, ge=0)
    next_page: int | None = Field(strict=True, ge=1)


class Address(BaseModel):
    line1: str = Field(repr=False)
    landmark: str | None = Field(default=None, repr=False)
    city: str
    pincode: str = Field(repr=False)


class NextAttempt(BaseModel):
    date: date
    slot: Slot


class ShipmentState(BaseModel):
    """Returned by every write."""

    awb: str
    status: str
    next_attempt: NextAttempt | None
    address: Address
    payment_mode: str
    payment_link: str | None = Field(default=None, repr=False)
    opted_out: bool


class TimelineEvent(BaseModel):
    at: datetime
    event: str
    detail: str = Field(repr=False)  # can contain an address or payment link


class Shipment(ShipmentState):
    timeline: list[TimelineEvent]


class Pincode(BaseModel):
    pincode: str = Field(repr=False)
    valid: bool
    serviceable: bool
