"""Validates NDR records and stores each one exactly once."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.ndrs.models import NDREvent, QuarantinedNDR
from api.ndrs.schemas import NDRIn, Record

KNOWN_REASONS = {
    "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
}
KNOWN_LANGUAGES = {"en", "hi", "hinglish", "ta"}
CLOCK_TOLERANCE = timedelta(minutes=10)


@dataclass(frozen=True)
class PageCounts:
    accepted: int
    duplicate: int
    quarantined: int


async def ingest_records(
    session: AsyncSession, records: list[Record], *, tenant_id: str, run_id: int
) -> PageCounts:
    """Store the valid records and quarantine the rest, in the caller's transaction."""
    now = datetime.now(UTC)
    events: list[dict[str, Any]] = []
    rejected: dict[str, dict[str, Any]] = {}  # by fingerprint
    rejected_count = 0

    for record in records:
        ndr, reasons = _validate(record, now)
        if ndr is None or reasons:
            rejected_count += 1
            row = _quarantine_row(record, reasons)
            rejected[row["fingerprint"]] = row | {"tenant_id": tenant_id, "last_run_id": run_id}
        else:
            events.append(_event_row(ndr) | {"tenant_id": tenant_id, "first_run_id": run_id})

    accepted = 0
    if events:
        # The unique constraint decides what is new, so overlapping scans cannot store an NDR twice.
        stored = await session.execute(
            insert(NDREvent)
            .values(events)
            .on_conflict_do_nothing(index_elements=["tenant_id", "ndr_id"])
            .returning(NDREvent.id)
        )
        accepted = len(stored.all())
        await session.execute(
            update(QuarantinedNDR)
            .where(
                QuarantinedNDR.tenant_id == tenant_id,
                QuarantinedNDR.ndr_id.in_([e["ndr_id"] for e in events]),
                QuarantinedNDR.resolved_at.is_(None),
            )
            .values(resolved_at=func.now())
        )
    if rejected:
        statement = insert(QuarantinedNDR).values(list(rejected.values()))
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["tenant_id", "fingerprint"],
                set_={
                    "times_seen": QuarantinedNDR.times_seen + 1,
                    "last_seen_at": func.now(),
                    "last_run_id": statement.excluded.last_run_id,
                    "reasons": statement.excluded.reasons,
                    "resolved_at": None,
                },
            )
        )
    return PageCounts(accepted, len(events) - accepted, rejected_count)


def _validate(record: Record, now: datetime) -> tuple[NDRIn | None, list[str]]:
    """Check the structure first, then whether the values are usable."""
    try:
        ndr = NDRIn.model_validate(record)
    except ValidationError as exc:
        # Field names and error types only: pydantic's messages can quote the values.
        errors = exc.errors(include_input=False, include_context=False)
        return None, sorted({f"{'.'.join(map(str, e['loc'])) or 'record'}:{e['type']}" for e in errors})

    reasons = []
    if normalise_phone(ndr.customer.phone) is None:
        reasons.append("customer.phone:invalid")
    if ndr.attempted_at > now + CLOCK_TOLERANCE:
        reasons.append("attempted_at:in_future")
    return ndr, reasons


def normalise_phone(phone: str) -> str | None:
    """Return a 10-digit Indian mobile number, or None if it is not one."""
    match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", re.sub(r"[ -]", "", phone))
    return match[1] if match else None


def _warnings(ndr: NDRIn) -> list[str]:
    """Oddities worth reviewing that should not stop a rescue."""
    warnings = []
    if ndr.reason_code not in KNOWN_REASONS:
        warnings.append("unknown_reason_code")
    if ndr.customer.preferred_language not in KNOWN_LANGUAGES | {None}:
        warnings.append("unknown_language")
    return warnings


def _event_row(ndr: NDRIn) -> dict[str, Any]:
    return {
        "ndr_id": ndr.ndr_id,
        "awb": ndr.awb,
        "brand": ndr.brand,
        "reason_code": ndr.reason_code,
        "courier_remark": ndr.courier_remark,
        "attempt_no": ndr.attempt_no,
        "attempted_at": ndr.attempted_at,
        "payment_mode": ndr.payment_mode,
        "cod_amount": ndr.cod_amount,
        "items": [item.model_dump() for item in ndr.items],
        "customer_name": ndr.customer.name,
        "phone": normalise_phone(ndr.customer.phone),
        "preferred_language": ndr.customer.preferred_language,
        "address_line1": ndr.address.line1,
        "city": ndr.address.city,
        "pincode": ndr.address.pincode,
        "warnings": _warnings(ndr),
    }


def _quarantine_row(record: Record, reasons: list[str]) -> dict[str, Any]:
    canonical = json.dumps(record, sort_keys=True).encode()
    fields = record if isinstance(record, dict) else {}
    return {
        "fingerprint": hashlib.sha256(canonical).hexdigest(),
        "ndr_id": _safe_id(fields.get("ndr_id")),
        "awb": _safe_id(fields.get("awb")),
        "reasons": reasons,
    }


def _safe_id(value: object) -> str | None:
    """Keep an ID only if it looks like one, so misplaced customer data is not stored here."""
    if isinstance(value, str) and re.fullmatch(r"(?=.*[A-Za-z])[A-Za-z0-9_-]{1,64}", value):
        return value
    return None
