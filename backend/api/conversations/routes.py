"""The customer chat. The token opens one conversation, so it travels in a header, never in a URL.

POST /conversations hands out a token and has no login until Phase 6. Do not expose it publicly
before then.
"""

import secrets
from datetime import UTC, date, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import RescueCase
from api.cases.rules import available_slots
from api.cases.service import is_opted_out
from api.conversations import flow, wording
from api.conversations.agent import Agent, CannotOpen, open_conversation
from api.conversations.models import Conversation, Message
from api.conversations.schemas import (
    AddressForm,
    AddressMessage,
    ChatMessage,
    ChatOut,
    ChatStarted,
    Choice,
    ChoiceMessage,
    MessageOut,
    SlotChoice,
    SlotMessage,
    StartChat,
)
from api.ndrs.models import NDREvent
from core.deps import Session, TenantId

router = APIRouter(tags=["conversations"])
Token = Annotated[str, Header(alias="X-Chat-Token", max_length=100)]
MAX_WAITING = 20  # unanswered messages, so a script cannot fill the database


@router.post("/conversations", status_code=201)
async def start_chat(body: StartChat, session: Session, tenant_id: TenantId) -> ChatStarted:
    """Open the chat for an NDR, or return the one it already has."""
    ndr = await session.scalar(
        select(NDREvent).where(NDREvent.tenant_id == tenant_id, NDREvent.ndr_id == body.ndr_id)
    )
    if ndr is None:
        raise HTTPException(404, "unknown_ndr")
    try:
        token = await open_conversation(session, ndr, datetime.now(UTC))
    except CannotOpen as exc:
        raise HTTPException(409, str(exc)) from None
    await session.commit()
    return ChatStarted(token=token)


@router.get("/chat")
async def read_chat(token: Token, session: Session, tenant_id: TenantId) -> ChatOut:
    return await _view(session, *await _find(session, tenant_id, token))


@router.post("/chat/messages", status_code=202)
async def send_message(
    body: ChatMessage, token: Token, request: Request, session: Session, tenant_id: TenantId
) -> ChatOut:
    """Save what the customer wrote or pressed. The answer appears in GET /chat."""
    chat, ndr = await _find(session, tenant_id, token)
    if chat.stage == "stopped" or await is_opted_out(session, tenant_id, ndr.phone):
        raise HTTPException(409, "ended")
    waiting = await session.scalar(
        select(func.count()).select_from(Message).where(Message.conversation_id == chat.id, ~Message.handled)
    )
    if (waiting or 0) >= MAX_WAITING:
        raise HTTPException(429, "too_many_messages")

    now = datetime.now(UTC)
    action = None if body.type == "text" else body.model_dump(mode="json")
    session.add(
        Message(
            conversation_id=chat.id,
            sender="customer",
            body=_as_text(body, chat.language),
            action=action,
            handled=False,
            at=now,
        )
    )
    chat.last_activity_at = now
    if body.type == "text" and flow.is_stop(body.text):
        chat.retry_at = None  # STOP does not wait for a slow TMS
    await session.commit()
    cast(Agent, request.app.state.agent).nudge()
    return await _view(session, chat, ndr)


async def _find(session: AsyncSession, tenant_id: str, token: str) -> tuple[Conversation, NDREvent]:
    row = (
        await session.execute(
            select(Conversation, NDREvent)
            .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
            .where(Conversation.tenant_id == tenant_id, Conversation.token == token)
        )
    ).one_or_none()
    if row is None or not secrets.compare_digest(row[0].token, token):
        raise HTTPException(404, "unknown_chat")
    return row[0], row[1]


async def _view(session: AsyncSession, chat: Conversation, ndr: NDREvent) -> ChatOut:
    messages = list(
        await session.scalars(select(Message).where(Message.conversation_id == chat.id).order_by(Message.id))
    )
    case_status = await session.scalar(select(RescueCase.status).where(RescueCase.ndr_event_id == ndr.id))
    language = chat.language
    status: str = "bot"
    if chat.stage == "stopped" or await is_opted_out(session, chat.tenant_id, ndr.phone):
        status = "ended"
    elif chat.stage == "team" or case_status == "operations":
        status = "team"
    thinking = any(not message.handled for message in messages)
    asking = status == "bot" and not thinking

    choices: list[str] = []
    slots: list[SlotChoice] = []
    form = None
    if asking and chat.stage == "asking":
        choices = ["reschedule", "correct_address", "pay_online", "no_longer_wants", "did_not_order", "human"]
    if asking and chat.stage == "confirm":
        choices = ["yes", "no"]
    if asking and chat.stage in ("slot", "address"):
        choices = ["no", "human"]
    if asking and chat.stage == "slot":
        slots = [
            SlotChoice(date=day, slot=slot, label=wording.when(day, slot.value, language))
            for day, options in available_slots(datetime.now(UTC))
            for slot in options
            if "date" not in chat.draft or date.fromisoformat(chat.draft["date"]) == day
        ]
    if asking and chat.stage == "address":
        form = AddressForm(
            labels={part: wording.label(part, language) for part in flow.ADDRESS_PARTS},
            values={part: chat.draft[part] for part in flow.ADDRESS_PARTS if part in chat.draft},
        )
    return ChatOut(
        language=language,
        status=status,
        thinking=thinking and status == "bot",
        messages=[MessageOut(id=m.id, sender=m.sender, body=m.body, at=m.at) for m in messages],
        choices=[Choice(value=value, label=wording.label(value, language)) for value in choices],
        slots=slots,
        address_form=form,
        labels={key: wording.label(key, language) for key in ("send", "write")},
    )


def _as_text(body: ChatMessage, language: str) -> str:
    """How a pressed button looks in the chat."""
    if isinstance(body, ChoiceMessage):
        return wording.label(body.value, language)
    if isinstance(body, SlotMessage):
        return wording.when(body.date, body.slot.value, language)
    if isinstance(body, AddressMessage):
        return f"{body.line1}, {body.landmark}, {body.pincode}"
    return body.text
