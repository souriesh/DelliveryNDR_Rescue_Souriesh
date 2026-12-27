from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


def _storable(value: str) -> str:
    if "\x00" in value:  # valid JSON, but PostgreSQL cannot store it
        raise ValueError("contains a null character")
    return value


Text = Annotated[str, AfterValidator(_storable)]
RequiredText = Annotated[Text, Field(pattern=r"\S")]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


# The TMS record, as recorded in docs/tms-api-notes.md. Structure only: whether the
# values make sense is checked separately, in service.py.


class ItemIn(BaseModel):
    sku: Text
    name: Text
    qty: int


class CustomerIn(BaseModel):
    name: Text
    phone: RequiredText
    preferred_language: Text | None = None


class AddressIn(BaseModel):
    # May be blank or wrong: that is often why the delivery failed.
    line1: Text
    city: Text
    pincode: Text


class NDRIn(BaseModel):
    ndr_id: Identifier
    awb: Identifier
    brand: RequiredText
    reason_code: RequiredText
    courier_remark: Text | None = None
    attempt_no: int = Field(strict=True, ge=1, le=1000)
    attempted_at: AwareDatetime
    payment_mode: RequiredText
    cod_amount: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    customer: CustomerIn
    address: AddressIn
    items: list[ItemIn]


# API responses. None of these contain customer data: api/operations has the endpoints that do.


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class NDROut(Response):
    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    attempt_no: int
    attempted_at: datetime
    preferred_language: str | None
    warnings: list[str]
    received_at: datetime


class NDRList(Response):
    total: int
    brands: list[str]
    reasons: list[str]
    items: list[NDROut]


class QuarantineOut(Response):
    ndr_id: str | None
    awb: str | None
    reasons: list[str]
    times_seen: int
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None


class RunOut(Response):
    id: int
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    pages: int
    fetched: int
    accepted: int
    duplicate: int
    quarantined: int
    error: str | None


class TestNDRIn(BaseModel):
    reason_code: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ]
    language: Literal["en", "hi", "hinglish", "ta"]


class TestNDROut(BaseModel):
    ndr_id: str


class IngestionStatus(Response):
    ndrs: int
    quarantined: int
    recent_runs: list[RunOut]


Record = Any  # an unvalidated record, exactly as the TMS sent it
