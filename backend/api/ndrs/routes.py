"""NDR endpoints for the console, and the webhook for the TMS."""

from typing import Annotated, cast

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, or_, select

from api.ndrs.models import IngestionRun, NDREvent, QuarantinedNDR
from api.ndrs.poller import Poller
from api.ndrs.schemas import (
    IngestionStatus,
    NDRList,
    NDROut,
    QuarantineOut,
    RunOut,
    TestNDRIn,
    TestNDROut,
)
from core.deps import Limit, Offset, Session, TenantId
from integrations.tms.client import TMSClient, TMSError

router = APIRouter(prefix="/ndrs", tags=["ndrs"])


@router.get("")
async def list_ndrs(
    session: Session,
    tenant_id: TenantId,
    search: Annotated[str, Query(max_length=64)] = "",
    brand: Annotated[str, Query(max_length=200)] = "",
    reason: Annotated[str, Query(max_length=200)] = "",
    limit: Limit = 50,
    offset: Offset = 0,
) -> NDRList:
    """Stored NDRs, most recent delivery attempt first."""
    mine = NDREvent.tenant_id == tenant_id
    wanted = [mine]
    if text := search.strip():
        wanted.append(
            or_(
                NDREvent.awb.icontains(text, autoescape=True),
                NDREvent.ndr_id.icontains(text, autoescape=True),
            )
        )
    if brand:
        wanted.append(NDREvent.brand == brand)
    if reason:
        wanted.append(NDREvent.reason_code == reason)
    total = await session.scalar(select(func.count()).select_from(NDREvent).where(*wanted))
    brands = await session.scalars(select(NDREvent.brand).where(mine).distinct().order_by(NDREvent.brand))
    reasons = await session.scalars(
        select(NDREvent.reason_code).where(mine).distinct().order_by(NDREvent.reason_code)
    )
    rows = await session.scalars(
        select(NDREvent)
        .where(*wanted)
        .order_by(NDREvent.attempted_at.desc(), NDREvent.id)
        .limit(limit)
        .offset(offset)
    )
    return NDRList(
        total=total or 0,
        brands=list(brands),
        reasons=list(reasons),
        items=[NDROut.model_validate(row) for row in rows],
    )


@router.get("/ingestion")
async def ingestion_status(session: Session, tenant_id: TenantId) -> IngestionStatus:
    """How many NDRs are stored, and how the latest runs went."""
    ndrs = await session.scalar(
        select(func.count()).select_from(NDREvent).where(NDREvent.tenant_id == tenant_id)
    )
    quarantined = await session.scalar(
        select(func.count())
        .select_from(QuarantinedNDR)
        .where(QuarantinedNDR.tenant_id == tenant_id, QuarantinedNDR.resolved_at.is_(None))
    )
    runs = await session.scalars(
        select(IngestionRun)
        .where(IngestionRun.tenant_id == tenant_id)
        .order_by(IngestionRun.id.desc())
        .limit(10)
    )
    return IngestionStatus(
        ndrs=ndrs or 0,
        quarantined=quarantined or 0,
        recent_runs=[RunOut.model_validate(run) for run in runs],
    )


@router.get("/quarantine")
async def list_quarantine(
    session: Session, tenant_id: TenantId, limit: Limit = 50, offset: Offset = 0
) -> list[QuarantineOut]:
    """Records that failed validation, unresolved first."""
    rows = await session.scalars(
        select(QuarantinedNDR)
        .where(QuarantinedNDR.tenant_id == tenant_id)
        .order_by(QuarantinedNDR.resolved_at.is_not(None), QuarantinedNDR.last_seen_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [QuarantineOut.model_validate(row) for row in rows]


@router.post("/check", status_code=202)
async def check_now(request: Request) -> None:
    """Look for new NDRs soon, instead of at the next scheduled check."""
    cast(Poller, request.app.state.poller).check_now()


@router.post("/test", status_code=201)
async def create_test_ndr(body: TestNDRIn, request: Request) -> TestNDROut:
    """For demos: the TMS sandbox creates a new failed delivery, and we fetch it from the feed as usual."""
    tms = cast(TMSClient, request.app.state.tms)
    try:
        ndr_id = await tms.create_test_ndr(reason_code=body.reason_code, language=body.language)
    except TMSError:
        raise HTTPException(503, "tms_unavailable") from None
    cast(Poller, request.app.state.poller).check_now(quick=True)
    return TestNDROut(ndr_id=ndr_id)


@router.post("/webhook", status_code=202)
async def ndr_created_webhook(request: Request) -> None:
    """Receives ndr.created. The body is ignored: its format and signature are not documented.

    It only prompts an early check of the feed, so a forged or malformed call cannot add data.
    """
    cast(Poller, request.app.state.poller).nudge()
