"""Responses for the console. Several hold customer data, so never log them."""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from integrations.tms.models import Slot

ChatStatus = Literal["open", "completed", "opted_out"]
# assistant: it answers. waiting: a person must take it. operator: a person has it. off: finished.
AgentStatus = Literal["assistant", "waiting", "operator", "off"]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TakeOver(Request):
    from_owner: str | None = None  # names the colleague, to take the chat from them


class Release(Request):
    to: Literal["assistant", "team"]


class ManualMessage(Request):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$")
    ] = Field(repr=False)
    client_id: UUID  # the same for every retry of one message


class ChatSummary(BaseModel):
    ndr_id: str
    awb: str
    brand: str
    customer_name: str
    reason_code: str
    status: ChatStatus
    agent: AgentStatus
    needs_person: bool
    owner: str | None
    case_status: str
    resolution: str | None
    delivery_date: date | None
    delivery_slot: Slot | None
    handoff_reason: str | None
    last_message: str
    last_sender: str
    last_message_at: datetime


class ChatList(BaseModel):
    total: int
    waiting: int  # across all chats, whatever the filters
    brands: list[str]
    items: list[ChatSummary]


class MessageOut(BaseModel):
    id: int
    sender: str
    operator: str | None
    body: str
    intent: str | None
    at: datetime


class ActionOut(BaseModel):
    """One write. It has happened only when `status` is succeeded."""

    kind: str
    status: str
    error: str | None
    requested_at: datetime
    finished_at: datetime | None


class EventOut(BaseModel):
    at: datetime
    actor: str
    operator: str | None
    event: str
    detail: dict[str, str]


class TimelineEvent(EventOut):
    """One line of a shipment's timeline. `actor` can also be courier, bot or tms."""

    ndr_id: str | None  # None when it is about the shipment, not one failed attempt


class ShipmentSeen(BaseModel):
    status: str
    since: datetime
    checked_at: datetime


class ChatDetail(ChatSummary):
    phone: str
    language: str
    address: str
    payment_mode: str
    cod_amount: float
    items: list[dict[str, Any]]
    courier_remark: str | None
    attempt_no: int
    attempted_at: datetime
    newer_ndr_exists: bool
    stage: str
    intent: str | None
    collected: dict[str, Any]
    chosen: dict[str, Any] | None
    retrying_at: datetime | None
    messages: list[MessageOut]
    actions: list[ActionOut]
    history: list[EventOut]
    shipment: ShipmentSeen | None
    owned_since: datetime | None
    not_to_assistant: str | None  # why it cannot be given back to the assistant


class ShipmentLive(BaseModel):
    """Read from the TMS just now."""

    status: str
    delivery_date: date | None
    delivery_slot: Slot | None
    address: str
    payment_mode: str
    payment_link: str | None
    opted_out: bool
    events: list[dict[str, str]]
    checked_at: datetime


class BrandResult(BaseModel):
    brand: str
    ndrs: int
    conversations: int
    replied: int
    booked: int
    delivered: int | None
    failed: int
    returned: int


class Metrics(BaseModel):
    """None means there is no evidence yet. It never means zero."""

    brands: list[BrandResult]
    ndrs: int
    shipments: int
    conversations: int
    replied: int
    response_rate: float | None
    contacted_in_30_min: float | None
    resolved_by_assistant: int
    resolved_with_person: int
    waiting_for_person: int

    booked: int  # reattempts confirmed by the TMS, whatever happened next
    upcoming: int
    awaiting_result: int
    delivered: int | None
    failed: int
    returned: int
    success_rate: float | None
    rto_rate: float | None
    median_minutes_to_resolve: float | None
    average_minutes_to_reply: float | None

    delivery_signal: bool  # whether we know which TMS status means delivered
    checked: int
    unknown_statuses: list[str]

    ai_cost: float
    ai_calls: int
    human_chats: int
    human_cost: float | None
    booked_value: float
    rescued_value: float | None
    rto_cost_low: int
    rto_cost_high: int
    cost_per_booking: float | None
    cost_per_rescue: float | None
