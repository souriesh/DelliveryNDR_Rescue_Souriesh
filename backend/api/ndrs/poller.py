"""Keeps the database in step with the TMS feed.

- Every 5 minutes: a full scan from page 1. This is what makes ingestion reliable.
- Every minute in between, or when a webhook arrives: a check of the last pages.

Each page is saved in its own transaction, so a crash loses at most the page in hand,
and the next full scan reads it again.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable

from sqlalchemy import func, update

from api.ndrs.models import IngestionRun
from api.ndrs.service import ingest_records
from core.db import Sessions
from integrations.tms.client import TMSClient, TMSError
from integrations.tms.feed import scan_pages, tail_pages
from integrations.tms.models import NDRPage

log = logging.getLogger(__name__)

FULL_SCAN_EVERY = 300.0
TAIL_CHECK_EVERY = 60.0
MIN_GAP = 10.0  # between runs, however many webhooks arrive


class Poller:
    """Run only one per API key: the rate limit is tracked in memory."""

    def __init__(
        self,
        tms: TMSClient,
        sessions: Sessions,
        tenant_id: str,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._tms = tms
        self._sessions = sessions
        self._tenant_id = tenant_id
        self._clock = clock
        self._last_total = 0
        self._next_full = clock()
        self._wake = asyncio.Event()
        self._quick = False  # the next run only needs the newest page

    def nudge(self) -> None:
        """Look again soon, instead of at the next scheduled time."""
        self._wake.set()

    def check_now(self, *, quick: bool = False) -> None:
        """The same, for someone who is waiting. `quick` reads only the end, where new NDRs appear."""
        self._quick = quick
        self._wake.set()

    async def run_forever(self) -> None:
        while True:
            self._wake.clear()
            await self.run_once()
            await asyncio.sleep(MIN_GAP)
            try:
                await asyncio.wait_for(self._wake.wait(), TAIL_CHECK_EVERY - MIN_GAP)
            except TimeoutError:
                pass

    async def run_once(self) -> None:
        """Run a full scan if one is due, otherwise a tail check. Never raises, so polling never stops."""
        quick, self._quick = self._quick and self._last_total > 0, False
        full_due = self._clock() >= self._next_full and not quick
        started = self._clock()
        try:
            succeeded = await (self.full_scan() if full_due else self.tail_check())
        except Exception as exc:  # noqa: BLE001
            # Type only: database error messages can contain customer data.
            log.error("Ingestion failed: %s", type(exc).__name__)
            succeeded = False
        if full_due and succeeded:
            self._next_full = started + FULL_SCAN_EVERY

    async def full_scan(self) -> bool:
        return await self._run("full", scan_pages(self._tms))

    async def tail_check(self) -> bool:
        return await self._run("tail", tail_pages(self._tms, self._last_total))

    async def _run(self, kind: str, pages: AsyncIterator[NDRPage]) -> bool:
        run_id = await self._start_run(kind)
        try:
            async for page in pages:
                await self._save_page(run_id, page)
                self._last_total = page.total
        except TMSError as exc:
            # Client errors are written to be safe to store: no values, no customer data.
            await self._finish_run(run_id, "failed", str(exc))
            return False
        await self._finish_run(run_id, "completed", None)
        return True

    async def _start_run(self, kind: str) -> int:
        async with self._sessions.begin() as session:
            # Only one run is active at a time, so any other was cut off by a crash or shutdown.
            await session.execute(
                update(IngestionRun)
                .where(IngestionRun.tenant_id == self._tenant_id, IngestionRun.status == "running")
                .values(status="interrupted", finished_at=func.now())
            )
            run = IngestionRun(tenant_id=self._tenant_id, kind=kind, status="running")
            session.add(run)
            await session.flush()
            return run.id

    async def _save_page(self, run_id: int, page: NDRPage) -> None:
        async with self._sessions.begin() as session:
            counts = await ingest_records(session, page.data, tenant_id=self._tenant_id, run_id=run_id)
            await session.execute(
                update(IngestionRun)
                .where(IngestionRun.id == run_id)
                .values(
                    pages=IngestionRun.pages + 1,
                    fetched=IngestionRun.fetched + len(page.data),
                    accepted=IngestionRun.accepted + counts.accepted,
                    duplicate=IngestionRun.duplicate + counts.duplicate,
                    quarantined=IngestionRun.quarantined + counts.quarantined,
                )
            )

    async def _finish_run(self, run_id: int, status: str, error: str | None) -> None:
        async with self._sessions.begin() as session:
            run = await session.get_one(IngestionRun, run_id)
            run.status = status
            run.error = error
            run.finished_at = func.now()
        log.info(
            "Run %d (%s) %s: %d pages, %d fetched, %d new, %d duplicate, %d quarantined",
            run_id,
            run.kind,
            status,
            run.pages,
            run.fetched,
            run.accepted,
            run.duplicate,
            run.quarantined,
        )
