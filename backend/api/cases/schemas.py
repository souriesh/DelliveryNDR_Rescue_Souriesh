from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from integrations.tms.models import Slot

# Requests. Address fields use repr=False so they cannot leak through logs.


def _line(pattern: str) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, max_length=200, pattern=pattern)


# One line of text with at least one letter or digit, in any script.
Line = Annotated[str, _line(r"^[^\x00-\x1f]*\w[^\x00-\x1f]*$")]
LineWithNumber = Annotated[str, _line(r"^[^\x00-\x1f]*\d[^\x00-\x1f]*$")]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Reschedule(Request):
    type: Literal["reschedule"]
    date: date
    slot: Slot


class CorrectAddress(Request):
    """An address fix alone does not schedule a delivery, so a slot is needed too."""

    type: Literal["correct_address"]
    line1: LineWithNumber = Field(repr=False)  # must include the house number
    # Only a new address needs one. service.py refuses to leave it out for a new house or street.
    landmark: Line | None = Field(default=None, repr=False)
    pincode: Annotated[str, _line(r"^[1-9][0-9]{5}$")] = Field(repr=False)
    city: Line | None = Field(default=None, repr=False)  # the current city is kept if not given
    date: date
    slot: Slot


class PayOnline(Request):
    """A payment link alone does not schedule a delivery, so a slot is needed too."""

    type: Literal["pay_online"]
    date: date
    slot: Slot


class ReturnToOrigin(Request):
    """Cannot be undone, so the caller must state that the customer confirmed it."""

    type: Literal["return_to_origin"]
    reason: Literal["did_not_order", "no_longer_wants"]
    confirmed: Literal[True]


Resolution = Reschedule | CorrectAddress | PayOnline | ReturnToOrigin
ResolutionBody = Annotated[Resolution, Field(discriminator="type")]


# Responses. None of these contain customer data: api/operations has the endpoints that do.


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SlotsOut(Response):
    date: date
    slots: list[Slot]


class OperationOut(Response):
    kind: str
    status: str
    error: str | None
    finished_at: datetime | None


class AuditOut(Response):
    at: datetime
    actor: str
    event: str
    detail: dict[str, str]


class CaseSummary(Response):
    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    status: str
    resolution: str | None  # the type only: the details can include an address
    delivery_date: date | None
    delivery_slot: Slot | None
    handoff_reason: str | None
    updated_at: datetime | None


class CaseList(Response):
    total: int
    items: list[CaseSummary]


class CaseOut(CaseSummary):
    opted_out: bool
    last_error: str | None
    next_try_at: datetime | None  # set only while the TMS is failing
    operations: list[OperationOut]
    history: list[AuditOut]
