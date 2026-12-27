"""What the operations desk sees and does. There is no login yet, and these return customer data:
keep them off the public internet.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import ColumnElement, Select, and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import AuditEvent, OptOut, RescueCase, TMSOperation
from api.cases.service import NotAllowed, newer_ndr_exists
from api.conversations import control
from api.conversations.agent import NOTES, Agent
from api.conversations.models import Conversation, Message
from api.ndrs.models import NDREvent
from api.operations.metrics import load_metrics
from api.operations.models import ShipmentCheck
from api.operations.outcomes import save_check
from api.operations.schemas import (
    ActionOut,
    AgentStatus,
    ChatDetail,
    ChatList,
    ChatStatus,
    ChatSummary,
    EventOut,
    ManualMessage,
    MessageOut,
    Metrics,
    Release,
    ShipmentLive,
    ShipmentSeen,
    TakeOver,
    TimelineEvent,
)
from api.operations.timeline import load_timeline
from core.deps import Limit, NamedOperator, Offset, Session, TenantId, get_sessions
from core.live import BEAT, Changes, message, stream
from integrations.tms.client import TMSClient, TMSError

router = APIRouter(prefix="/operations", tags=["operations"])

_opted_out: ColumnElement[bool] = or_(
    Conversation.stage == "stopped",
    exists().where(OptOut.tenant_id == NDREvent.tenant_id, OptOut.phone == NDREvent.phone),
)
_agent: ColumnElement[str] = case(
    (_opted_out, "off"),
    (Conversation.owner.is_not(None), "operator"),
    (or_(Conversation.stage == "team", func.coalesce(RescueCase.status, "") == "operations"), "waiting"),
    (Conversation.stage == "done", "off"),
    else_="assistant",
)
_status: ColumnElement[str] = case(
    (_opted_out, "opted_out"), (Conversation.stage == "done", "completed"), else_="open"
)


@router.get("/live")
async def follow(request: Request) -> StreamingResponse:
    """Says which kind of data changed, never the data itself. The console then loads what it shows."""
    changes = cast(Changes, request.app.state.changes)
    if changes.full:
        raise HTTPException(503, "too_many_open_pages")
    return stream(topic_events(changes))


async def topic_events(changes: Changes) -> AsyncIterator[str]:
    with changes.listen() as listener:
        yield BEAT  # opens the connection
        while (changed := await listener.next()) is not None:
            yield message(json.dumps(sorted(changed))) if changed else BEAT


@router.get("/conversations")
async def list_conversations(
    session: Session,
    tenant_id: TenantId,
    awb: Annotated[str, Query(max_length=64)] = "",
    brand: Annotated[str, Query(max_length=200)] = "",
    status: ChatStatus | None = None,
    agent: AgentStatus | None = None,
    order: Literal["latest", "oldest"] = "latest",
    limit: Limit = 25,
    offset: Offset = 0,
) -> ChatList:
    """Every chat, latest message first unless `order` is oldest."""
    wanted = []
    if awb.strip():
        wanted.append(NDREvent.awb.icontains(awb.strip(), autoescape=True))
    if brand:
        wanted.append(NDREvent.brand == brand)
    if status:
        wanted.append(_status == status)
    if agent:
        wanted.append(_agent == agent)

    total = await session.scalar(_chats(tenant_id, func.count()).where(*wanted))
    brands = await session.scalars(_chats(tenant_id, NDREvent.brand).distinct().order_by(NDREvent.brand))
    rows = await session.execute(
        _summaries(tenant_id)
        .where(*wanted)
        .order_by(
            *((Message.at, Message.id) if order == "oldest" else (Message.at.desc(), Message.id.desc()))
        )
        .limit(limit)
        .offset(offset)
    )
    return ChatList(
        total=total or 0,
        waiting=await _count_waiting(session, tenant_id),
        brands=list(brands),
        items=[ChatSummary(**_summary(row)) for row in rows],
    )


@router.get("/conversations/{ndr_id}")
async def get_conversation(ndr_id: str, session: Session, tenant_id: TenantId) -> ChatDetail:
    return await _detail(session, tenant_id, ndr_id)


@router.post("/conversations/{ndr_id}/take-over")
async def take_over(
    ndr_id: str, body: TakeOver, operator: NamedOperator, request: Request, tenant_id: TenantId
) -> ChatDetail:
    """The assistant is silent from the moment this returns."""
    return await _change(
        request,
        tenant_id,
        ndr_id,
        lambda session: control.take_over(session, tenant_id, ndr_id, operator, from_owner=body.from_owner),
    )


@router.post("/conversations/{ndr_id}/release")
async def release(
    ndr_id: str, body: Release, operator: NamedOperator, request: Request, tenant_id: TenantId
) -> ChatDetail:
    return await _change(
        request,
        tenant_id,
        ndr_id,
        lambda session: control.release(session, tenant_id, ndr_id, operator, body.to),
    )


@router.post("/conversations/{ndr_id}/messages", status_code=201)
async def send_message(
    ndr_id: str, body: ManualMessage, operator: NamedOperator, request: Request, tenant_id: TenantId
) -> ChatDetail:
    """Only the operator who has the chat can write in it."""
    return await _change(
        request,
        tenant_id,
        ndr_id,
        lambda session: control.send(session, tenant_id, ndr_id, operator, body.text, str(body.client_id)),
    )


@router.post("/conversations/{ndr_id}/shipment")
async def check_shipment(
    ndr_id: str, request: Request, session: Session, tenant_id: TenantId
) -> ShipmentLive:
    """Read the shipment from the TMS now. Only on request, because the rate limit is shared."""
    awb = await session.scalar(
        select(NDREvent.awb).where(NDREvent.tenant_id == tenant_id, NDREvent.ndr_id == ndr_id)
    )
    if awb is None:
        raise HTTPException(404, "unknown_ndr")
    try:
        shipment = await cast(TMSClient, request.app.state.tms).get_shipment(awb)
    except TMSError:
        raise HTTPException(503, "tms_unavailable") from None
    now = datetime.now(UTC)
    await save_check(session, tenant_id, shipment, now)
    await session.commit()
    where, booked = shipment.address, shipment.next_attempt
    return ShipmentLive(
        status=shipment.status,
        delivery_date=booked.date if booked else None,
        delivery_slot=booked.slot if booked else None,
        address=", ".join(filter(None, (where.line1, where.landmark, where.city, where.pincode))),
        payment_mode=shipment.payment_mode,
        payment_link=shipment.payment_link,
        opted_out=shipment.opted_out,
        events=[{"at": event.at.isoformat(), "event": event.event} for event in shipment.timeline],
        checked_at=now,
    )


@router.get("/shipments/{awb}/timeline")
async def timeline(awb: str, session: Session, tenant_id: TenantId) -> list[TimelineEvent]:
    events = await load_timeline(session, tenant_id, awb)
    if not events:
        raise HTTPException(404, "unknown_shipment")
    return events


@router.get("/metrics")
async def metrics(request: Request, session: Session, tenant_id: TenantId) -> Metrics:
    return await load_metrics(
        session,
        tenant_id,
        datetime.now(UTC),
        delivered=request.app.state.delivered_statuses,
        human_cost_per_chat=request.app.state.human_cost_per_chat,
        waiting=await _count_waiting(session, tenant_id),
    )


async def _change(
    request: Request, tenant_id: str, ndr_id: str, change: Callable[[AsyncSession], Awaitable[None]]
) -> ChatDetail:
    """Make one change in its own transaction, then return the chat as it is now."""
    sessions = get_sessions(request)
    try:
        async with sessions.begin() as session:
            await change(session)
    except control.UnknownChat:
        raise HTTPException(404, "unknown_chat") from None
    except NotAllowed as exc:
        raise HTTPException(409, exc.code) from None
    cast(Agent, request.app.state.agent).nudge()
    async with sessions() as session:
        return await _detail(session, tenant_id, ndr_id)


# Queries


def _chats(tenant_id: str, *columns: Any) -> Select[Any]:
    return (
        select(*columns)
        .select_from(Conversation)
        .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
        .outerjoin(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
        .where(Conversation.tenant_id == tenant_id)
    )


def _summaries(tenant_id: str) -> Select[Any]:
    latest = (
        select(func.max(Message.id))
        .where(Message.conversation_id == Conversation.id)
        .correlate(Conversation)
        .scalar_subquery()
    )
    return _chats(
        tenant_id,
        Conversation,
        NDREvent,
        RescueCase,
        Message,
        _agent.label("agent"),
        _status.label("status"),
    ).join(Message, Message.id == latest)


async def _count_waiting(session: AsyncSession, tenant_id: str) -> int:
    return await session.scalar(_chats(tenant_id, func.count()).where(_agent == "waiting")) or 0


def _summary(row: Any) -> dict[str, Any]:
    ndr, rescue, message = row.NDREvent, row.RescueCase, row.Message
    chosen = (rescue.resolution if rescue else None) or {}
    return {
        "ndr_id": ndr.ndr_id,
        "awb": ndr.awb,
        "brand": ndr.brand,
        "customer_name": ndr.customer_name,
        "reason_code": ndr.reason_code,
        "status": row.status,
        "agent": row.agent,
        "needs_person": row.agent == "waiting",
        "owner": row.Conversation.owner,
        "case_status": rescue.status if rescue else "open",
        "resolution": chosen.get("type"),
        "delivery_date": date.fromisoformat(chosen["date"]) if "date" in chosen else None,
        "delivery_slot": chosen.get("slot"),
        "handoff_reason": rescue.handoff_reason if rescue else None,
        "last_message": message.body[:120],
        "last_sender": message.sender,
        "last_message_at": message.at,
    }


async def _detail(session: AsyncSession, tenant_id: str, ndr_id: str) -> ChatDetail:
    row = (await session.execute(_summaries(tenant_id).where(NDREvent.ndr_id == ndr_id))).one_or_none()
    if row is None:
        raise HTTPException(404, "unknown_chat")
    chat, ndr, rescue = row.Conversation, row.NDREvent, row.RescueCase
    case_id = rescue.id if rescue else None

    messages = list(
        await session.scalars(select(Message).where(Message.conversation_id == chat.id).order_by(Message.id))
    )
    actions = await session.scalars(
        select(TMSOperation).where(TMSOperation.case_id == case_id).order_by(TMSOperation.id)
    )
    history = await session.scalars(
        select(AuditEvent)
        .where(
            or_(
                AuditEvent.conversation_id == chat.id,
                and_(AuditEvent.case_id.is_not(None), AuditEvent.case_id == case_id),
            )
        )
        .order_by(AuditEvent.id)
    )
    seen = await session.scalar(
        select(ShipmentCheck).where(ShipmentCheck.tenant_id == tenant_id, ShipmentCheck.awb == ndr.awb)
    )
    intents = [message.intent for message in messages if message.intent]
    return ChatDetail(
        **_summary(row),
        phone=ndr.phone,
        language=chat.language,
        address=", ".join(filter(None, (ndr.address_line1, ndr.city, ndr.pincode))),
        payment_mode=ndr.payment_mode,
        cod_amount=float(ndr.cod_amount),
        items=ndr.items,
        courier_remark=ndr.courier_remark,
        attempt_no=ndr.attempt_no,
        attempted_at=ndr.attempted_at,
        newer_ndr_exists=await newer_ndr_exists(session, ndr),
        stage=chat.stage,
        intent=intents[-1] if intents else None,
        collected={key: value for key, value in chat.draft.items() if key not in NOTES},
        chosen=rescue.resolution if rescue else None,
        retrying_at=rescue.next_try_at if rescue and rescue.failures else None,
        messages=[
            MessageOut(
                id=message.id,
                sender=message.sender,
                operator=message.operator,
                body=message.body,
                intent=message.intent,
                at=message.at,
            )
            for message in messages
        ],
        actions=[
            ActionOut(
                kind=action.kind,
                status=action.status,
                error=action.error,
                requested_at=action.created_at,
                finished_at=action.finished_at,
            )
            for action in actions
        ],
        history=[
            EventOut(
                at=event.at,
                actor=event.actor,
                operator=event.operator,
                event=event.event,
                detail=event.detail,
            )
            for event in history
        ],
        shipment=ShipmentSeen(status=seen.status, since=seen.status_since, checked_at=seen.checked_at)
        if seen
        else None,
        owned_since=chat.owned_since,
        not_to_assistant=await control.why_not_assistant(session, chat, ndr, rescue),
    )
