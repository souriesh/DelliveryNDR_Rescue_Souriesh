"""Decides whether a customer's choice is allowed, and saves the TMS writes it needs.

Nothing here writes to the TMS. writer.py does that, from what is saved here.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.brands.service import load_rules
from api.cases.models import AuditEvent, OptOut, RescueCase, TMSOperation
from api.cases.rules import slot_problem
from api.cases.schemas import CorrectAddress, PayOnline, Resolution, ReturnToOrigin
from api.ndrs.models import NDREvent
from core.db import Sessions
from integrations.tms.client import TMSClient, TMSRejected

# Runs first inside the transaction, and raises if the caller may no longer act. Whatever it locks
# stays locked until the choice is saved.
Guard = Callable[[AsyncSession], Awaitable[None]]

RTO_REASONS = {
    "did_not_order": "Customer says they did not order this",
    "no_longer_wants": "Customer no longer wants the order",
}


class NotAllowed(Exception):
    """The request breaks a rule. The code is safe to show and to log."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class UnknownNDR(Exception):
    pass


async def choose_resolution(
    sessions: Sessions,
    tms: TMSClient,
    tenant_id: str,
    ndr_id: str,
    choice: Resolution,
    *,
    actor: str,
    operator: str | None = None,
    now: datetime | None = None,
    guard: Guard | None = None,
) -> None:
    """Save the customer's choice. Repeating the same one changes nothing.

    A different choice after the first goes to operations: the TMS would accept it as a
    second booking.
    """
    if isinstance(choice, CorrectAddress):
        await check_pincode(tms, choice.pincode)

    now = now or datetime.now(UTC)
    wanted: dict[str, Any] = choice.model_dump(mode="json")
    async with sessions.begin() as session:
        if guard:
            await guard(session)
        case, ndr = await _lock_case(session, tenant_id, ndr_id)

        if case.resolution is not None:
            if case.resolution != wanted:
                session.add(_audit(case, actor, "change_requested", {"type": choice.type}, operator))
                hand_to_operations(session, case, "change_requested")
            return

        # A person may still settle a case that was handed over before any choice was made.
        if case.status != "open" and not (case.status == "operations" and actor == "operator"):
            raise NotAllowed(case.status)  # opted_out, or already with operations
        if await _has_opt_out(session, case):
            raise NotAllowed("opted_out")  # the TMS refuses later writes for this shipment
        if await newer_ndr_exists(session, ndr):
            raise NotAllowed("newer_ndr_exists")
        rules = await load_rules(session, tenant_id, ndr.brand)
        if actor == "customer" and choice.type not in rules.actions:
            raise NotAllowed("not_allowed_for_brand")  # staff may still make an exception
        if not isinstance(choice, ReturnToOrigin) and (
            problem := slot_problem(choice.date, choice.slot, now)
        ):
            raise NotAllowed(problem)
        if isinstance(choice, PayOnline) and ndr.payment_mode != "COD":
            raise NotAllowed("not_cash_on_delivery")
        if isinstance(choice, CorrectAddress) and not choice.landmark and choice.line1 != ndr.address_line1:
            raise NotAllowed("landmark_required")

        case.resolution = wanted
        case.status = "writing"
        case.handoff_reason = None
        case.next_try_at = now
        detail: dict[str, str] = {
            key: wanted[key] for key in ("type", "date", "slot", "reason") if key in wanted
        }
        session.add(_audit(case, actor, "resolution_chosen", detail, operator))
        for kind, params in _operations(choice, ndr):
            await _add_operation(session, case, kind, params)


async def opt_out(
    sessions: Sessions,
    tenant_id: str,
    ndr_id: str,
    *,
    actor: str,
    operator: str | None = None,
    now: datetime | None = None,
) -> None:
    """Suppress the phone number now, then tell the TMS after any writes already saved.

    The TMS refuses later writes once a customer has opted out.
    """
    async with sessions.begin() as session:
        case, ndr = await _lock_case(session, tenant_id, ndr_id)
        await session.execute(
            insert(OptOut)
            .values(tenant_id=tenant_id, phone=ndr.phone, case_id=case.id)
            .on_conflict_do_nothing(index_elements=["tenant_id", "phone"])
        )
        if await _has_opt_out(session, case):
            return
        if case.status == "open":
            case.status = "opted_out"
        case.next_try_at = now or datetime.now(UTC)
        session.add(_audit(case, actor, "opt_out_requested", {}, operator))
        await _add_operation(session, case, "opt_out", {})


async def hand_over(
    sessions: Sessions, tenant_id: str, ndr_id: str, reason: str, *, guard: Guard | None = None
) -> None:
    """Give the case to operations, whatever state it is in. A write already saved still finishes."""
    async with sessions.begin() as session:
        if guard:
            await guard(session)
        case, _ = await _lock_case(session, tenant_id, ndr_id)
        hand_to_operations(session, case, reason)


async def _has_opt_out(session: AsyncSession, case: RescueCase) -> bool:
    found = await session.scalar(
        select(exists().where(TMSOperation.case_id == case.id, TMSOperation.kind == "opt_out"))
    )
    return bool(found)


async def is_opted_out(session: AsyncSession, tenant_id: str, phone: str) -> bool:
    """Check this before every message to a customer."""
    found = await session.scalar(select(exists().where(OptOut.tenant_id == tenant_id, OptOut.phone == phone)))
    return bool(found)


def hand_to_operations(session: AsyncSession, case: RescueCase, reason: str) -> None:
    """The first reason is kept: it is what operations must look at."""
    if case.status == "operations":
        return
    case.status = "operations"
    case.handoff_reason = reason
    session.add(_audit(case, "system", "handed_to_operations", {"reason": reason}))


async def check_pincode(tms: TMSClient, pincode: str) -> None:
    try:
        result = await tms.check_pincode(pincode)
    except TMSRejected as exc:
        if exc.status == 404:
            raise NotAllowed("pincode_not_valid") from None
        raise
    if not result.valid:
        raise NotAllowed("pincode_not_valid")
    if not result.serviceable:
        raise NotAllowed("pincode_not_serviceable")


async def _lock_case(session: AsyncSession, tenant_id: str, ndr_id: str) -> tuple[RescueCase, NDREvent]:
    """Get or create the case, and hold it until the transaction ends so requests take turns."""
    ndr = await session.scalar(
        select(NDREvent).where(NDREvent.tenant_id == tenant_id, NDREvent.ndr_id == ndr_id)
    )
    if ndr is None:
        raise UnknownNDR
    await session.execute(
        insert(RescueCase)
        .values(tenant_id=tenant_id, ndr_event_id=ndr.id)
        .on_conflict_do_nothing(index_elements=["ndr_event_id"])
    )
    case = await session.scalar(select(RescueCase).where(RescueCase.ndr_event_id == ndr.id).with_for_update())
    assert case is not None
    return case, ndr


async def newer_ndr_exists(session: AsyncSession, ndr: NDREvent) -> bool:
    """Only the latest failed attempt of a shipment can be acted on."""
    found = await session.scalar(
        select(
            exists().where(
                NDREvent.tenant_id == ndr.tenant_id,
                NDREvent.awb == ndr.awb,
                NDREvent.attempted_at > ndr.attempted_at,
            )
        )
    )
    return bool(found)


def _operations(choice: Resolution, ndr: NDREvent) -> list[tuple[str, dict[str, str]]]:
    """The writes a choice needs, in the order they must be sent."""
    if isinstance(choice, ReturnToOrigin):
        return [("rto", {"reason": RTO_REASONS[choice.reason]})]

    book = ("reattempt", {"date": choice.date.isoformat(), "slot": choice.slot.value})
    if isinstance(choice, CorrectAddress):
        address = {
            "line1": choice.line1,
            **({"landmark": choice.landmark} if choice.landmark else {}),
            "city": choice.city or ndr.city,
            "pincode": choice.pincode,
        }
        return [("address", address), book]
    if isinstance(choice, PayOnline):
        return [("payment_mode", {}), book]
    return [book]


async def _add_operation(session: AsyncSession, case: RescueCase, kind: str, params: dict[str, str]) -> None:
    session.add(TMSOperation(case_id=case.id, kind=kind, params=params, idempotency_key=str(uuid.uuid4())))
    await session.flush()  # one at a time, so ids follow the sending order


def _audit(
    case: RescueCase, actor: str, event: str, detail: dict[str, str], operator: str | None = None
) -> AuditEvent:
    return AuditEvent(case_id=case.id, actor=actor, event=event, detail=detail, operator=operator)
