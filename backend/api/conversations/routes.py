"""The customer chat. The token opens one conversation, so it travels in a header, never in a URL.

POST /conversations hands out a token, so it must not be reachable by customers.
"""

import secrets
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.brands.service import load_rules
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
from core.db import Sessions
from core.deps import Session, TenantId, get_sessions
from core.live import BEAT, Changes, message, stream

router = APIRouter(tags=["conversations"])
Token = Annotated[str, Header(alias="X-Chat-Token", max_length=100)]
CONTROLS = ("send", "write", "speak", "stop", "listen", "cancel", "start", "voice_note")
# The buttons under the first question, and the action that a brand must allow for each.
FIRST_CHOICES = {
    "reschedule": "reschedule",
    "correct_address": "correct_address",
    "pay_online": "pay_online",
    "no_longer_wants": "return_to_origin",
    "did_not_order": "return_to_origin",
}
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
    return await _view(session, *await find_chat(session, tenant_id, token))


@router.get("/chat/live")
async def follow_chat(token: Token, request: Request, tenant_id: TenantId) -> StreamingResponse:
    """The chat now, and again each time it changes, for as long as the page is open."""
    sessions, changes = get_sessions(request), cast(Changes, request.app.state.changes)
    if changes.full:
        raise HTTPException(503, "too_many_open_pages")
    async with sessions() as session:  # not the shared one: that stays open as long as the response
        await find_chat(session, tenant_id, token)
    return stream(chat_events(changes, sessions, tenant_id, token))


async def chat_events(changes: Changes, sessions: Sessions, tenant_id: str, token: str) -> AsyncIterator[str]:
    last = ""
    with changes.listen() as listener:
        changed: set[str] | None = {"chats"}
        while changed is not None:
            if "chats" in changed:
                async with sessions() as session:
                    view = (
                        await _view(session, *await find_chat(session, tenant_id, token))
                    ).model_dump_json()
                if view != last:
                    last = view
                    yield message(view)
            elif not changed:
                yield BEAT
            changed = await listener.next()


@router.post("/chat/messages", status_code=202)
async def send_message(
    body: ChatMessage, token: Token, request: Request, session: Session, tenant_id: TenantId
) -> ChatOut:
    """Save what the customer wrote or pressed. The answer arrives through GET /chat/live."""
    chat, ndr = await find_chat(session, tenant_id, token)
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
            body=_as_text(body, chat),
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


async def find_chat(session: AsyncSession, tenant_id: str, token: str) -> tuple[Conversation, NDREvent]:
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
    elif chat.stage == "team" or chat.owner is not None or case_status == "operations":
        status = "team"
    thinking = any(not message.handled for message in messages)
    asking = status == "bot" and not thinking

    choices: list[str] = []
    slots: list[SlotChoice] = []
    form = None
    if asking and chat.stage == "asking":
        allowed = (await load_rules(session, chat.tenant_id, ndr.brand)).actions
        choices = [value for value, action in FIRST_CHOICES.items() if action in allowed] + ["human"]
    if asking and chat.stage in ("confirm", "confirm_stop"):
        choices = ["yes", "no"]
    if asking and chat.stage == "slot":
        choices = ["no", "human"]
    if asking and chat.stage in ("address", "pincode"):
        skip = ["skip"] if chat.stage == "pincode" and "pincode" in chat.draft else []
        choices = [*skip, "keep_address", "no", "human"]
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
        choices=[Choice(value=value, label=_label(value, chat)) for value in choices],
        slots=slots,
        address_form=form,
        labels={key: wording.label(key, language) for key in CONTROLS},
        voice=status != "ended" and chat.stage not in ("address", "pincode"),
    )


def _label(value: str, chat: Conversation) -> str:
    """Next to a form there is no question that "No" could answer."""
    leaves_form = value == "no" and chat.stage in ("slot", "address", "pincode")
    return wording.label("something_else" if leaves_form else value, chat.language)


def _as_text(body: ChatMessage, chat: Conversation) -> str:
    """How a pressed button looks in the chat."""
    language = chat.language
    if isinstance(body, ChoiceMessage):
        return _label(body.value, chat)
    if isinstance(body, SlotMessage):
        return wording.when(body.date, body.slot.value, language)
    if isinstance(body, AddressMessage):
        return f"{body.line1}, {body.landmark}, {body.pincode}"
    return body.text
