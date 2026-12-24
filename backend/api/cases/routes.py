"""Rescue cases, for the console. The two POST endpoints write to the TMS."""

from datetime import UTC, date, datetime
from typing import Any, cast

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases import service
from api.cases.models import AuditEvent, RescueCase, TMSOperation
from api.cases.rules import available_slots
from api.cases.schemas import AuditOut, CaseList, CaseOut, CaseSummary, OperationOut, ResolutionBody, SlotsOut
from api.cases.writer import Writer
from api.conversations.control import operator_may_resolve
from api.ndrs.models import NDREvent
from core.deps import Limit, Offset, OperatorName, Session, TenantId, get_sessions
from integrations.tms.client import TMSError

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("")
async def list_cases(
    session: Session, tenant_id: TenantId, limit: Limit = 50, offset: Offset = 0
) -> CaseList:
    """NDRs that someone has acted on, latest change first."""
    mine = RescueCase.tenant_id == tenant_id
    total = await session.scalar(select(func.count()).select_from(RescueCase).where(mine))
    rows = await session.execute(
        select(NDREvent, RescueCase)
        .join(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
        .where(mine)
        .order_by(RescueCase.updated_at.desc(), RescueCase.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return CaseList(total=total or 0, items=[CaseSummary(**_summary(ndr, case)) for ndr, case in rows])


@router.get("/slots")
async def list_slots() -> list[SlotsOut]:
    """The delivery slots a customer can choose right now."""
    return [SlotsOut(date=day, slots=slots) for day, slots in available_slots(datetime.now(UTC))]


@router.get("/{ndr_id}")
async def get_case(ndr_id: str, session: Session, tenant_id: TenantId) -> CaseOut:
    return await _load(session, tenant_id, ndr_id)


@router.post("/{ndr_id}/resolution", status_code=202)
async def choose_resolution(
    ndr_id: str,
    body: ResolutionBody,
    operator: OperatorName,
    request: Request,
    session: Session,
    tenant_id: TenantId,
) -> CaseOut:
    """Save the customer's choice and start writing it to the TMS.

    It is only certain once the case says `resolved`. A different choice after the first one
    is not applied: the case goes to operations. If there is a chat, take it over first.
    """
    try:
        await service.choose_resolution(
            get_sessions(request),
            request.app.state.tms,
            tenant_id,
            ndr_id,
            body,
            actor="operator",
            operator=operator or None,
            guard=operator_may_resolve(tenant_id, ndr_id, operator),
        )
    except service.UnknownNDR:
        raise HTTPException(404, "unknown_ndr") from None
    except service.NotAllowed as exc:
        raise HTTPException(409, exc.code) from None
    except TMSError:
        raise HTTPException(503, "pincode_check_unavailable") from None
    cast(Writer, request.app.state.writer).nudge()
    return await _load(session, tenant_id, ndr_id)


@router.post("/{ndr_id}/opt-out", status_code=202)
async def opt_out(
    ndr_id: str, operator: OperatorName, request: Request, session: Session, tenant_id: TenantId
) -> CaseOut:
    """STOP. The phone number is suppressed before this returns; the TMS is told right after."""
    try:
        await service.opt_out(
            get_sessions(request), tenant_id, ndr_id, actor="operator", operator=operator or None
        )
    except service.UnknownNDR:
        raise HTTPException(404, "unknown_ndr") from None
    cast(Writer, request.app.state.writer).nudge()
    return await _load(session, tenant_id, ndr_id)


async def _load(session: AsyncSession, tenant_id: str, ndr_id: str) -> CaseOut:
    row = (
        await session.execute(
            select(NDREvent, RescueCase)
            .outerjoin(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
            .where(NDREvent.tenant_id == tenant_id, NDREvent.ndr_id == ndr_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "unknown_ndr")
    ndr, case = row
    opted_out = await service.is_opted_out(session, tenant_id, ndr.phone)
    operations: list[TMSOperation] = []
    history: list[AuditEvent] = []
    if case:
        operations = list(
            await session.scalars(
                select(TMSOperation).where(TMSOperation.case_id == case.id).order_by(TMSOperation.id)
            )
        )
        history = list(
            await session.scalars(
                select(AuditEvent).where(AuditEvent.case_id == case.id).order_by(AuditEvent.id)
            )
        )
    return CaseOut(
        **_summary(ndr, case),
        opted_out=opted_out,
        last_error=case.last_error if case else None,
        next_try_at=case.next_try_at if case and case.failures else None,
        operations=[OperationOut.model_validate(operation) for operation in operations],
        history=[AuditOut.model_validate(event) for event in history],
    )


def _summary(ndr: NDREvent, case: RescueCase | None) -> dict[str, Any]:
    chosen = (case.resolution if case else None) or {}
    return {
        "ndr_id": ndr.ndr_id,
        "awb": ndr.awb,
        "brand": ndr.brand,
        "reason_code": ndr.reason_code,
        "status": case.status if case else "open",
        "resolution": chosen.get("type"),
        "delivery_date": date.fromisoformat(chosen["date"]) if "date" in chosen else None,
        "delivery_slot": chosen.get("slot"),
        "handoff_reason": case.handoff_reason if case else None,
        "updated_at": case.updated_at if case else None,
    }
