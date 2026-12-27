"""Who may speak to the customer: the assistant or one operator.

`Conversation.owner` decides. Every change of control and every outgoing message locks the
conversation row first, so they take turns, and `control_epoch` tells the assistant that control
changed while it was thinking. Lock order is always conversation, then case.
"""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import AuditEvent, RescueCase
from api.cases.service import Guard, NotAllowed, is_opted_out
from api.conversations import flow
from api.conversations.models import Conversation, Message
from api.ndrs.models import NDREvent


class ControlChanged(Exception):
    """An operator took the chat, or gave it back, while the assistant was working on an answer."""


class UnknownChat(Exception):
    pass


async def lock(session: AsyncSession, tenant_id: str, ndr_id: str) -> tuple[Conversation, NDREvent]:
    row = (
        await session.execute(
            select(Conversation, NDREvent)
            .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
            .where(NDREvent.tenant_id == tenant_id, NDREvent.ndr_id == ndr_id)
            .with_for_update(of=Conversation)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if row is None:
        raise UnknownChat
    return row[0], row[1]


async def is_stopped(session: AsyncSession, chat: Conversation, ndr: NDREvent) -> bool:
    """Whether STOP was said, including one that is saved but not processed yet."""
    if chat.stage == "stopped" or await is_opted_out(session, chat.tenant_id, ndr.phone):
        return True
    waiting = await session.scalars(
        select(Message).where(Message.conversation_id == chat.id, ~Message.handled)
    )
    return any(said_stop(message) for message in waiting)


def said_stop(message: Message) -> bool:
    return message.action is None and flow.is_stop(message.body)


# For operators


async def take_over(
    session: AsyncSession, tenant_id: str, ndr_id: str, operator: str, *, from_owner: str | None = None
) -> None:
    """Silences the assistant when this commits.

    Taking a chat from a colleague means naming the current owner, so nobody is replaced by accident.
    """
    chat, ndr = await lock(session, tenant_id, ndr_id)
    if chat.owner == operator:
        return
    if await is_stopped(session, chat, ndr):
        raise NotAllowed("opted_out")
    if chat.owner is not None and from_owner != chat.owner:
        raise NotAllowed("owned_by_other")
    detail = {"from": "operator" if chat.owner else "team" if chat.stage == "team" else "assistant"}
    _give(chat, operator)
    session.add(_audit(chat, operator, "taken_over", detail))


async def release(
    session: AsyncSession, tenant_id: str, ndr_id: str, operator: str, to: Literal["assistant", "team"]
) -> None:
    """Give the chat back to the assistant, or to the queue for another person."""
    chat, ndr = await lock(session, tenant_id, ndr_id)
    if chat.owner is None:
        raise NotAllowed("not_taken_over")
    if chat.owner != operator:
        raise NotAllowed("owned_by_other")
    if to == "assistant":
        case = await session.scalar(
            select(RescueCase).where(RescueCase.ndr_event_id == ndr.id).with_for_update()
        )
        if problem := await why_not_assistant(session, chat, ndr, case):
            raise NotAllowed(problem)
        # It does not know what was agreed in the meantime, so it starts from the first question.
        # It says nothing until the customer writes.
        status = case.status if case else "open"
        chat.stage = {"writing": "writing", "resolved": "done"}.get(status, "asking")
        chat.draft, chat.misses, chat.last_activity_at = {}, 0, datetime.now(UTC)
        if case and case.status == "operations":
            case.status, case.handoff_reason = "open", None
    elif chat.stage not in ("stopped", "done"):
        chat.stage = "team"
        await session.execute(  # a person decided this, so the assistant must not pick it up again
            update(RescueCase)
            .where(RescueCase.ndr_event_id == ndr.id, RescueCase.handoff_reason == "no_reply")
            .values(handoff_reason="left_for_team")
        )
    _give(chat, None)
    session.add(_audit(chat, operator, "released", {"to": to}))


async def why_not_assistant(
    session: AsyncSession, chat: Conversation, ndr: NDREvent, case: RescueCase | None
) -> str | None:
    if await is_stopped(session, chat, ndr):
        return "opted_out"
    if case and case.status == "operations" and case.resolution is not None:
        return "needs_a_person"  # a change after booking, or a write the TMS refused
    return None


async def send(
    session: AsyncSession, tenant_id: str, ndr_id: str, operator: str, text: str, client_id: str
) -> None:
    chat, ndr = await lock(session, tenant_id, ndr_id)
    if chat.owner != operator:
        raise NotAllowed("not_owner")
    if await is_stopped(session, chat, ndr):
        raise NotAllowed("opted_out")
    sent = await session.scalar(
        select(Message.id).where(Message.conversation_id == chat.id, Message.client_id == client_id)
    )
    if sent is None:
        session.add(
            Message(
                conversation_id=chat.id,
                sender="operator",
                operator=operator,
                client_id=client_id,
                body=text,
                handled=True,
                at=datetime.now(UTC),
            )
        )


def operator_may_resolve(tenant_id: str, ndr_id: str, operator: str) -> Guard:
    """Staff must hold the chat, if there is one, before recording a choice."""

    async def check(session: AsyncSession) -> None:
        try:
            chat, _ = await lock(session, tenant_id, ndr_id)
        except UnknownChat:
            return
        if chat.owner != operator:
            raise NotAllowed("take_over_first")
        if chat.stage == "team":
            chat.stage = "writing"

    return check


# For the assistant


def assistant_may_act(chat: Conversation) -> Guard:
    """`chat` is the copy the assistant read before it started thinking."""

    async def check(session: AsyncSession) -> None:
        stored = await session.get_one(Conversation, chat.id, with_for_update=True)
        if stored.owner is not None or stored.control_epoch != chat.control_epoch:
            raise ControlChanged

    return check


async def resume_after_silence(session: AsyncSession, tenant_id: str, ndr_id: str) -> bool:
    """The customer writes after all, and silence was the only reason to involve a person."""
    chat, ndr = await lock(session, tenant_id, ndr_id)
    case = await session.scalar(select(RescueCase).where(RescueCase.ndr_event_id == ndr.id).with_for_update())
    if (
        chat.stage != "team"
        or chat.owner is not None
        or case is None
        or (case.status, case.handoff_reason, case.resolution) != ("operations", "no_reply", None)
        or await is_opted_out(session, tenant_id, ndr.phone)
    ):
        return False
    if "stage" in chat.draft:
        chat.stage = "confirm_stop"  # whether to stop is still the open question
    else:
        chat.stage, chat.draft = "asking", {}  # an old summary must not be booked by a late yes
    chat.misses = 0
    case.status, case.handoff_reason = "open", None
    session.add(AuditEvent(conversation_id=chat.id, actor="system", event="resumed", detail={}))
    return True


def _give(chat: Conversation, owner: str | None) -> None:
    chat.owner = owner
    chat.owned_since = datetime.now(UTC) if owner else None
    chat.retry_at = None
    chat.control_epoch += 1


def _audit(chat: Conversation, operator: str, event: str, detail: dict[str, str]) -> AuditEvent:
    return AuditEvent(
        conversation_id=chat.id, operator=operator, actor="operator", event=event, detail=detail
    )
