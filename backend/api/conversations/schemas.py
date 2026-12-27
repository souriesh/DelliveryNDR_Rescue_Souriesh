from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from integrations.tms.models import Slot


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


NoNull = StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$")
Part = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f]*$")
]


class StartChat(Request):
    ndr_id: str


class TextMessage(Request):
    type: Literal["text"]
    text: Annotated[str, NoNull] = Field(repr=False)


class ChoiceMessage(Request):
    type: Literal["choice"]
    value: Literal[
        "reschedule",
        "correct_address",
        "pay_online",
        "no_longer_wants",
        "did_not_order",
        "human",
        "yes",
        "no",
        "skip",
        "keep_address",
    ]


class SlotMessage(Request):
    type: Literal["slot"]
    date: date
    slot: Slot


class AddressMessage(Request):
    type: Literal["address"]
    line1: Part = Field(repr=False)
    landmark: Part = Field(repr=False)
    pincode: Part = Field(repr=False)


ChatMessage = Annotated[
    TextMessage | ChoiceMessage | SlotMessage | AddressMessage, Field(discriminator="type")
]


class ChatStarted(BaseModel):
    token: str


class MessageOut(BaseModel):
    id: int
    sender: str
    body: str
    at: datetime


class Choice(BaseModel):
    value: str
    label: str


class SlotChoice(BaseModel):
    date: date
    slot: Slot
    label: str


class AddressForm(BaseModel):
    labels: dict[str, str]
    values: dict[str, str]  # what the customer already gave


class ChatOut(BaseModel):
    """What the customer sees. Contains their own messages, so it needs the chat token."""

    language: str
    status: Literal["bot", "team", "ended"]
    thinking: bool  # a message is waiting for an answer
    messages: list[MessageOut]
    choices: list[Choice]
    slots: list[SlotChoice]
    address_form: AddressForm | None
    voice: bool  # whether they may speak. Not while we ask for an address.
    labels: dict[str, str]
