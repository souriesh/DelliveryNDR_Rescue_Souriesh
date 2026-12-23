"""Reads the NDR feed safely.

The TMS feed only has page numbers: no cursor, snapshot, sort or time filter.
When an NDR closes, later ones move up a page, so a single scan can skip records
without any error. The defence is to scan again and merge by NDR ID until the
feed settles.

A scan is clean if the total was the same on every page, matched the number of
distinct NDR IDs, and no record was rejected. The feed has settled when a clean
scan finds nothing new. An empty scan must also follow another clean, empty scan.
While any record is rejected, the outcome cannot be SETTLED.

Guaranteed:
- A failure is reported, and records fetched before it are returned.
- No NDR ID is returned twice, and unusable records are listed, not hidden.
- Every scan ends.

Not guaranteed:
- That every open NDR was found. SETTLED is strong evidence, not proof: an NDR can
  close before its page is read, arrive after it, or change later.
- That a returned NDR is still open.
"""

import logging
import math
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from integrations.tms.client import TMSBadResponse, TMSClient, TMSError
from integrations.tms.models import NDRPage

log = logging.getLogger(__name__)

MAX_PASSES = 4
PAGE_SIZE = 50
MAX_PAGES = 500  # 25,000 NDRs. Stops a feed whose pages never end.
MAX_TAIL_PAGES = 10


class Outcome(StrEnum):
    LIMIT_REACHED = "limit_reached"  # stopped at the requested count; more may exist
    SETTLED = "settled"  # see the module docstring for the exact rule
    UNSETTLED = "unsettled"  # still changing, or still has rejected records, after the last scan
    FAILED = "failed"  # stopped by an error; earlier records are kept


@dataclass(frozen=True)
class RejectedRecord:
    """A record we cannot identify. Holds its position only, never its content."""

    scan: int
    page: int
    position: int
    reason: str


@dataclass
class FeedResult:
    outcome: Outcome = Outcome.UNSETTLED
    records: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)  # by NDR ID
    rejected: list[RejectedRecord] = field(default_factory=list)  # a bad record repeats once per scan
    error: TMSError | None = None


async def scan_pages(tms: TMSClient) -> AsyncIterator[NDRPage]:
    """Yield every page once, from page 1. One scan can miss NDRs, so scan regularly."""
    page_number = 1
    for _ in range(MAX_PAGES):
        page = await tms.list_ndrs(page=page_number, per_page=PAGE_SIZE)
        next_page = _checked_next_page(page, page_number)
        yield page
        if next_page is None:
            return
        page_number = next_page
    raise TMSBadResponse(f"NDR feed did not end after {MAX_PAGES} pages")


async def tail_pages(tms: TMSClient, last_total: int) -> AsyncIterator[NDRPage]:
    """Yield the last pages, where new NDRs have been seen to appear.

    A cheap check between full scans, not a replacement: that order is not documented.
    """
    page_number = _last_page(last_total)
    for _ in range(MAX_TAIL_PAGES):
        page = await tms.list_ndrs(page=page_number, per_page=PAGE_SIZE)
        next_page = _checked_next_page(page, page_number)
        yield page
        if next_page is not None:
            page_number = next_page
        elif not page.data and _last_page(page.total) < page_number:
            page_number = _last_page(page.total)  # NDRs closed and the feed got shorter
        else:
            return


def _last_page(total: int) -> int:
    return max(1, math.ceil(total / PAGE_SIZE))


async def fetch_open_ndrs(
    tms: TMSClient, *, limit: int | None = None, max_passes: int = MAX_PASSES
) -> FeedResult:
    """Fetch up to `limit` distinct open NDRs, or all that can be found if limit is None."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least 1")
    if max_passes < 1:
        raise ValueError("max_passes must be at least 1")

    result = FeedResult()
    previous_empty = False
    try:
        for scan in range(1, max_passes + 1):
            known = len(result.records)
            clean, empty = await _scan(tms, result, scan, limit)
            if limit is not None and len(result.records) >= limit:
                result.outcome = Outcome.LIMIT_REACHED
                break
            if clean and len(result.records) == known and (previous_empty or not empty):
                result.outcome = Outcome.SETTLED
                break
            previous_empty = clean and empty
    except TMSError as exc:
        result.outcome = Outcome.FAILED
        result.error = exc
    return result


async def _scan(tms: TMSClient, result: FeedResult, scan: int, limit: int | None) -> tuple[bool, bool]:
    """Read every page once, adding to result. Returns whether the scan was clean, and whether it was empty."""
    seen: set[str] = set()
    rejected = 0
    totals: set[int] = set()

    async for page in scan_pages(tms):
        totals.add(page.total)
        for position, record in enumerate(page.data, start=1):
            reason = _problem(record)
            if reason:
                rejected += 1
                result.rejected.append(RejectedRecord(scan, page.page, position, reason))
                continue
            seen.add(record["ndr_id"])
            # A different NDR ID on a known AWB is a new failed attempt, so AWB is not compared.
            result.records.setdefault(record["ndr_id"], record)
            if limit is not None and len(result.records) >= limit:
                return False, False

        log.info(
            "Scan %d, page %d: %d records, %d NDRs so far",
            scan,
            page.page,
            len(page.data),
            len(result.records),
        )

    # A changed total, or a count that differs from it, means pages moved during the scan.
    # Rejected records are not counted towards it: one can hide a skipped NDR.
    return rejected == 0 and totals == {len(seen)}, not seen and rejected == 0


def _checked_next_page(page: NDRPage, requested: int) -> int | None:
    if page.page != requested:
        raise TMSBadResponse(f"Asked for page {requested}, received page {page.page}")
    if page.next_page is not None and page.next_page <= requested:
        raise TMSBadResponse(f"next_page did not advance past page {requested}")
    return page.next_page


def _problem(record: Any) -> str | None:
    """Only checks that a record can be identified. Full validation belongs to ingestion."""
    if not isinstance(record, dict):
        return "not_an_object"
    for name in ("ndr_id", "awb"):
        value = record.get(name)
        if not isinstance(value, str) or not value.strip():
            return f"invalid_{name}"
    return None
