"""NDR endpoints. There is no login until Phase 6, so none of them return customer data."""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.ndrs.models import IngestionRun, NDREvent, QuarantinedNDR
from api.ndrs.poller import Poller
from api.ndrs.schemas import IngestionStatus, NDRList, NDROut, QuarantineOut, RunOut
from core.db import Sessions

router = APIRouter(prefix="/ndrs", tags=["ndrs"])


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with cast(Sessions, request.app.state.sessions)() as session:
        yield session


def get_tenant_id(request: Request) -> str:
    return cast(str, request.app.state.tenant_id)


Session = Annotated[AsyncSession, Depends(get_session)]
TenantId = Annotated[str, Depends(get_tenant_id)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("")
async def list_ndrs(session: Session, tenant_id: TenantId, limit: Limit = 50, offset: Offset = 0) -> NDRList:
    """Stored NDRs, most recent delivery attempt first."""
    mine = NDREvent.tenant_id == tenant_id
    total = await session.scalar(select(func.count()).select_from(NDREvent).where(mine))
    rows = await session.scalars(
        select(NDREvent)
        .where(mine)
        .order_by(NDREvent.attempted_at.desc(), NDREvent.id)
        .limit(limit)
        .offset(offset)
    )
    return NDRList(total=total or 0, items=[NDROut.model_validate(row) for row in rows])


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


@router.post("/webhook", status_code=202)
async def ndr_created_webhook(request: Request) -> None:
    """Receives ndr.created. The body is ignored: its format and signature are not documented.

    It only prompts an early check of the feed, so a forged or malformed call cannot add data.
    """
    cast(Poller, request.app.state.poller).nudge()
