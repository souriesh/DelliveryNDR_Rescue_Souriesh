"""The numbers for the pilot, from stored data and TMS confirmations only.

A booking is not a rescue. A shipment counts as rescued only after the TMS reports it delivered.
"""

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from api.cases.models import AuditEvent, RescueCase, TMSOperation
from api.conversations.models import Conversation, LLMCall, Message
from api.ndrs.models import NDREvent
from api.operations.models import ShipmentCheck
from api.operations.outcomes import KNOWN_STATUSES, RETURNED, slot_end
from api.operations.schemas import BrandResult, Metrics

RTO_COST = (150, 200)  # INR per return in two-way freight, from the client brief
CONTACT_TARGET = timedelta(minutes=30)


def booking_outcome(
    params: dict[str, str],
    *,
    failed_again: bool,
    status: str | None,
    delivered: frozenset[str],
    now: datetime,
) -> str:
    """What became of one confirmed booking. Without evidence it is upcoming or awaiting_result."""
    if failed_again:
        return "failed"  # the courier reported another failed attempt after this booking
    if status in delivered:
        return "delivered"
    if status == RETURNED:
        return "failed"
    return "upcoming" if now < slot_end(params) else "awaiting_result"


async def load_metrics(
    session: AsyncSession,
    tenant_id: str,
    now: datetime,
    *,
    delivered: frozenset[str],
    human_cost_per_chat: Decimal | None,
    waiting: int,
) -> Metrics:
    mine = Conversation.tenant_id == tenant_id
    ndrs, shipments = (
        await session.execute(
            select(func.count(), func.count(NDREvent.awb.distinct())).where(NDREvent.tenant_id == tenant_id)
        )
    ).one()

    first_reply = (
        select(Message.conversation_id, func.min(Message.at).label("at"))
        .where(Message.sender == "customer")
        .group_by(Message.conversation_id)
        .subquery()
    )
    conversations, replied, reply_time, in_time = (
        await session.execute(
            select(
                func.count(),
                func.count(first_reply.c.at),
                func.avg(first_reply.c.at - Conversation.opened_at),
                func.count().filter(Conversation.opened_at - NDREvent.attempted_at <= CONTACT_TARGET),
            )
            .select_from(Conversation)
            .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
            .outerjoin(first_reply, first_reply.c.conversation_id == Conversation.id)
            .where(mine)
        )
    ).one()

    human_chats = await session.scalar(
        select(func.count(AuditEvent.conversation_id.distinct()))
        .join(Conversation, Conversation.id == AuditEvent.conversation_id)
        .where(mine, AuditEvent.event == "taken_over")
    )
    ai_calls, ai_cost = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(LLMCall.cost_inr), 0))
            .join(Conversation, Conversation.id == LLMCall.conversation_id)
            .where(mine)
        )
    ).one()

    # Every reattempt and return that the TMS confirmed, at most one per case.
    newer = aliased(NDREvent)
    by_person = exists().where(
        AuditEvent.case_id == RescueCase.id,
        AuditEvent.event == "resolution_chosen",
        AuditEvent.actor.in_(("operator", "console")),
    )
    taken_over = exists().where(
        AuditEvent.conversation_id == Conversation.id,
        AuditEvent.event == "taken_over",
        AuditEvent.at < TMSOperation.finished_at,
    )
    failed_again = exists().where(
        newer.tenant_id == NDREvent.tenant_id,
        newer.awb == NDREvent.awb,
        newer.attempted_at > TMSOperation.finished_at,
    )
    confirmed = (
        await session.execute(
            select(
                NDREvent.awb,
                NDREvent.brand,
                NDREvent.cod_amount,
                TMSOperation.kind,
                TMSOperation.params,
                (by_person | taken_over).label("person"),
                failed_again.label("failed_again"),
                ShipmentCheck.status,
            )
            .select_from(TMSOperation)
            .join(RescueCase, RescueCase.id == TMSOperation.case_id)
            .join(NDREvent, NDREvent.id == RescueCase.ndr_event_id)
            .outerjoin(Conversation, Conversation.ndr_event_id == NDREvent.id)
            .outerjoin(
                ShipmentCheck,
                and_(ShipmentCheck.tenant_id == NDREvent.tenant_id, ShipmentCheck.awb == NDREvent.awb),
            )
            .where(
                RescueCase.tenant_id == tenant_id,
                TMSOperation.kind.in_(("reattempt", "rto")),
                TMSOperation.status == "succeeded",
            )
        )
    ).all()
    resolve_time = await session.scalar(
        select(
            func.percentile_cont(0.5).within_group(
                func.extract("epoch", TMSOperation.finished_at - NDREvent.attempted_at)
            )
        )
        .select_from(TMSOperation)
        .join(RescueCase, RescueCase.id == TMSOperation.case_id)
        .join(NDREvent, NDREvent.id == RescueCase.ndr_event_id)
        .where(
            RescueCase.tenant_id == tenant_id,
            TMSOperation.kind.in_(("reattempt", "rto")),
            TMSOperation.status == "succeeded",
        )
    )

    checks = {
        awb: status
        for awb, status in await session.execute(
            select(ShipmentCheck.awb, ShipmentCheck.status).where(ShipmentCheck.tenant_id == tenant_id)
        )
    }
    returned = {awb for awb, status in checks.items() if status == RETURNED}
    returned |= {row.awb for row in confirmed if row.kind == "rto"}

    outcomes: Counter[str] = Counter()
    by_brand: Counter[tuple[str, str]] = Counter()
    booked_value = rescued_value = Decimal(0)
    for row in confirmed:
        if row.kind != "reattempt":
            continue
        outcome = booking_outcome(
            row.params, failed_again=row.failed_again, status=row.status, delivered=delivered, now=now
        )
        outcomes[outcome] += 1
        by_brand[row.brand, "booked"] += 1
        by_brand[row.brand, outcome] += 1
        if outcome in ("upcoming", "awaiting_result"):
            booked_value += row.cod_amount
        if outcome == "delivered":
            rescued_value += row.cod_amount

    signal = bool(delivered)
    received = await session.execute(
        select(
            NDREvent.brand, func.count(NDREvent.id), func.count(Conversation.id), func.count(first_reply.c.at)
        )
        .outerjoin(Conversation, Conversation.ndr_event_id == NDREvent.id)
        .outerjoin(first_reply, first_reply.c.conversation_id == Conversation.id)
        .where(NDREvent.tenant_id == tenant_id)
        .group_by(NDREvent.brand)
        .order_by(NDREvent.brand)
    )
    came_back = await session.execute(
        select(NDREvent.brand, func.count(NDREvent.awb.distinct()))
        .where(NDREvent.tenant_id == tenant_id, NDREvent.awb.in_(returned))
        .group_by(NDREvent.brand)
    )
    returned_by_brand = {brand: number for brand, number in came_back}
    brands = [
        BrandResult(
            brand=brand,
            ndrs=total,
            conversations=chats,
            replied=answered,
            booked=by_brand[brand, "booked"],
            delivered=by_brand[brand, "delivered"] if signal else None,
            failed=by_brand[brand, "failed"],
            returned=returned_by_brand.get(brand, 0),
        )
        for brand, total, chats, answered in received
    ]
    rescued, booked = outcomes["delivered"], outcomes.total()
    with_person = sum(row.person for row in confirmed)
    human_cost = None if human_cost_per_chat is None else human_cost_per_chat * (human_chats or 0)
    cost = ai_cost + (human_cost or 0)
    return Metrics(
        brands=brands,
        ndrs=ndrs,
        shipments=shipments,
        conversations=conversations,
        replied=replied,
        response_rate=_share(replied, conversations),
        contacted_in_30_min=_share(in_time, conversations),
        resolved_by_assistant=len(confirmed) - with_person,
        resolved_with_person=with_person,
        waiting_for_person=waiting,
        booked=booked,
        upcoming=outcomes["upcoming"],
        awaiting_result=outcomes["awaiting_result"],
        delivered=rescued if signal else None,
        failed=outcomes["failed"],
        returned=len(returned),
        # Without a delivered signal only failures are visible, so a rate would be wrong.
        success_rate=_share(rescued, rescued + outcomes["failed"]) if signal else None,
        rto_rate=_share(len(returned), len(returned) + rescued) if signal else None,
        median_minutes_to_resolve=None if resolve_time is None else float(resolve_time) / 60,
        average_minutes_to_reply=None if reply_time is None else reply_time.total_seconds() / 60,
        delivery_signal=signal,
        checked=len(checks),
        unknown_statuses=sorted(set(checks.values()) - KNOWN_STATUSES - delivered),
        ai_cost=float(ai_cost),
        ai_calls=ai_calls,
        human_chats=human_chats or 0,
        human_cost=None if human_cost is None else float(human_cost),
        booked_value=float(booked_value),
        rescued_value=float(rescued_value) if signal else None,
        rto_cost_low=RTO_COST[0],
        rto_cost_high=RTO_COST[1],
        cost_per_booking=float(cost / booked) if booked else None,
        cost_per_rescue=float(cost / rescued) if rescued else None,
    )


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None
