from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Identity, Index, Numeric, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base


class Conversation(Base):
    """The chat about one NDR."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    ndr_event_id: Mapped[int] = mapped_column(ForeignKey("ndr_events.id"), unique=True)
    token: Mapped[str] = mapped_column(Text, unique=True)  # opens the chat, so treat it like a password
    language: Mapped[str] = mapped_column(Text)
    # The customer asked for this language, so what they write in no longer changes it.
    language_chosen: Mapped[bool] = mapped_column(server_default="false")
    # asking, address, slot or confirm: waiting for the customer. writing: waiting for the TMS.
    # done: finished. stopped: STOP. team: handed to operations, so the bot stays silent.
    stage: Mapped[str] = mapped_column(Text)
    draft: Mapped[dict[str, Any]] = mapped_column(JSONB)  # can hold an address: customer data
    misses: Mapped[int] = mapped_column(server_default="0")  # messages in a row that led nowhere
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set while the TMS is down
    # Set while a person has the chat. Nothing automatic may be sent then. See control.py.
    owner: Mapped[str | None] = mapped_column(Text)  # the name they typed
    owned_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Goes up each time control changes, so an answer prepared before that is recognised and dropped.
    control_epoch: Mapped[int] = mapped_column(server_default="0")


class Message(Base):
    """Customer data: never log it or send it to an AI provider."""

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_unhandled", "conversation_id", postgresql_where=text("NOT handled")),
        UniqueConstraint("conversation_id", "client_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    sender: Mapped[str] = mapped_column(Text)  # customer, bot or operator
    operator: Mapped[str | None] = mapped_column(Text)
    client_id: Mapped[str | None] = mapped_column(Text)  # from the console, so a retry is not sent twice
    intent: Mapped[str | None] = mapped_column(Text)  # what a customer message was understood as
    body: Mapped[str] = mapped_column(Text)
    action: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # set when a button or form was used
    handled: Mapped[bool]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LLMCall(Base):
    """What each AI call cost. Never what was said."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    model: Mapped[str] = mapped_column(Text)
    ok: Mapped[bool]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    milliseconds: Mapped[int]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
