"""Sends saved operations to the TMS, one case at a time and in order.

Every operation is saved with its idempotency key before it is sent, and the shipment is read
before each round. So after a timeout, a crash or a restart it can simply run again: finished
work is recognised, and anything else is sent again with the same key.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update

from api.cases.models import AuditEvent, RescueCase, TMSOperation
from api.cases.rules import slot_problem
from api.cases.service import hand_to_operations
from api.ndrs.models import NDREvent
from core.db import Sessions
from integrations.tms.client import TMSAuthError, TMSClient, TMSError, TMSInvalidRequest, TMSRejected
from integrations.tms.models import ShipmentState, Slot

log = logging.getLogger(__name__)

CHECK_EVERY = 15.0
MAX_PARALLEL = 5
FIRST_RETRY = 30.0
MAX_RETRY = 900.0


class Writer:
    """Run one per database. Two would send the same keys twice, which the TMS replays safely."""

    def __init__(
        self,
        tms: TMSClient,
        sessions: Sessions,
        tenant_id: str,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        first_retry: float = FIRST_RETRY,
    ) -> None:
        self._tms = tms
        self._sessions = sessions
        self._tenant_id = tenant_id
        self._now = now
        self._first_retry = first_retry
        self._wake = asyncio.Event()
        self._running: dict[int, asyncio.Task[None]] = {}
        self._parallel = asyncio.Semaphore(MAX_PARALLEL)

    def nudge(self) -> None:
        """Look for saved operations now, instead of at the next check."""
        self._wake.set()

    async def run_forever(self) -> None:
        try:
            while True:
                self._wake.clear()
                try:
                    await self._start_due()
                except Exception as exc:  # noqa: BLE001 - keep going, for example when the database restarts
                    log.error("Could not look for TMS writes: %s", type(exc).__name__)
                try:
                    await asyncio.wait_for(self._wake.wait(), CHECK_EVERY)
                except TimeoutError:
                    pass
        finally:
            tasks = list(self._running.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run_due(self, only: int | None = None) -> None:
        """Send everything that is due now, and wait for it, or only for one case."""
        await self._start_due()
        if tasks := [task for case_id, task in self._running.items() if only in (None, case_id)]:
            await asyncio.wait(tasks)

    async def _start_due(self) -> None:
        async with self._sessions() as session:
            due = list(
                await session.scalars(
                    select(RescueCase.id)
                    .join(TMSOperation, TMSOperation.case_id == RescueCase.id)
                    .where(
                        RescueCase.tenant_id == self._tenant_id,
                        TMSOperation.status == "pending",
                        RescueCase.next_try_at <= self._now(),
                    )
                    .distinct()
                )
            )
        for case_id in due:
            # Checked with no await before the task is recorded, so a case never runs twice at once.
            if case_id not in self._running:
                self._running[case_id] = asyncio.create_task(self._run_case(case_id))

    async def _run_case(self, case_id: int) -> None:
        try:
            async with self._parallel:
                try:
                    await self._send_pending(case_id)
                except TMSError as exc:
                    # Client errors are written to be safe to store: no values, no customer data.
                    await self._try_later(case_id, str(exc), getattr(exc, "retry_after", 0.0))
                except Exception as exc:  # noqa: BLE001 - one bad case must not stop the others
                    await self._try_later(case_id, type(exc).__name__, 0.0)
        except Exception as exc:  # noqa: BLE001 - it stays pending, so a later check picks it up
            log.error("Case %d could not be updated: %s", case_id, type(exc).__name__)
        finally:
            del self._running[case_id]
            self._wake.set()  # something may have been added while this case was running

    async def _send_pending(self, case_id: int) -> None:
        async with self._sessions() as session:
            awb = await session.scalar(
                select(NDREvent.awb)
                .join(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
                .where(RescueCase.id == case_id)
            )
            assert awb is not None
            pending = list(
                await session.scalars(
                    select(TMSOperation)
                    .where(TMSOperation.case_id == case_id, TMSOperation.status == "pending")
                    .order_by(TMSOperation.id)
                )
            )

        if not pending:
            return  # finished by an earlier round

        shipment: ShipmentState
        try:
            shipment = await self._tms.get_shipment(awb)
        except TMSRejected as exc:
            if not _is_final(exc):
                raise
            await self._fail(pending[0], exc.code)
            return  # an opt-out behind it is sent on the next check

        stopped = False
        for operation in pending:
            if stopped and operation.kind != "opt_out":
                continue  # cancelled when the one before it failed
            if _is_done(operation, shipment):
                await self._succeed(operation, "already_in_tms")
                continue
            error = _blocker(operation, shipment, self._now())
            if error is None:
                try:
                    shipment = await self._send(awb, operation)
                except TMSInvalidRequest:
                    error = "INVALID_REQUEST"
                except TMSRejected as exc:
                    if not _is_final(exc):
                        raise
                    error = exc.code
                else:
                    if not _is_done(operation, shipment):
                        error = "UNEXPECTED_RESULT"
            if error is None:
                await self._succeed(operation, "sent")
            else:
                await self._fail(operation, error)
                stopped = True

    async def _send(self, awb: str, operation: TMSOperation) -> ShipmentState:
        params, key = operation.params, operation.idempotency_key
        match operation.kind:
            case "address":
                return await self._tms.update_address(
                    awb,
                    line1=params["line1"],
                    landmark=params.get("landmark"),
                    city=params["city"],
                    pincode=params["pincode"],
                    idempotency_key=key,
                )
            case "payment_mode":
                return await self._tms.switch_to_prepaid(awb, idempotency_key=key)
            case "reattempt":
                day, slot = _booking(operation)
                return await self._tms.schedule_reattempt(
                    awb, day=day, slot=slot, note="Chosen by customer", idempotency_key=key
                )
            case "rto":
                return await self._tms.mark_rto(awb, reason=params["reason"], idempotency_key=key)
            case "opt_out":
                return await self._tms.opt_out(awb, idempotency_key=key)
        raise ValueError("unknown operation kind")

    async def _succeed(self, operation: TMSOperation, how: str) -> None:
        async with self._sessions.begin() as session:
            case = await session.get_one(RescueCase, operation.case_id, with_for_update=True)
            stored = await session.get_one(TMSOperation, operation.id)
            stored.status, stored.finished_at = "succeeded", self._now()
            case.failures = 0
            case.last_error = None
            session.add(
                AuditEvent(
                    case_id=case.id,
                    actor="system",
                    event="tms_confirmed",
                    detail={"operation": operation.kind, "how": how},
                )
            )
            # The reattempt or RTO is always the last write of a resolution.
            if operation.kind in ("reattempt", "rto") and case.status == "writing":
                case.status = "resolved"
        log.info("Case %d: %s confirmed by the TMS (%s)", operation.case_id, operation.kind, how)

    async def _fail(self, operation: TMSOperation, code: str) -> None:
        """Stop the resolution and give the case to a person. A pending opt-out is still sent."""
        now = self._now()
        async with self._sessions.begin() as session:
            case = await session.get_one(RescueCase, operation.case_id, with_for_update=True)
            stored = await session.get_one(TMSOperation, operation.id)
            stored.status, stored.error, stored.finished_at = "failed", code, now
            await session.flush()
            await session.execute(
                update(TMSOperation)
                .where(
                    TMSOperation.case_id == case.id,
                    TMSOperation.status == "pending",
                    TMSOperation.kind != "opt_out",
                )
                .values(status="cancelled", finished_at=now)
            )
            session.add(
                AuditEvent(
                    case_id=case.id,
                    actor="system",
                    event="tms_write_failed",
                    detail={"operation": operation.kind, "code": code},
                )
            )
            hand_to_operations(session, case, code)
        log.warning("Case %d: %s failed (%s)", operation.case_id, operation.kind, code)

    async def _try_later(self, case_id: int, error: str, wait: float) -> None:
        async with self._sessions.begin() as session:
            case = await session.get_one(RescueCase, case_id, with_for_update=True)
            delay = max(wait, min(self._first_retry * 2 ** min(case.failures, 10), MAX_RETRY))
            case.failures += 1
            case.last_error = error
            case.next_try_at = self._now() + timedelta(seconds=delay)
        log.warning("Case %d: trying again in %.0fs (%s)", case_id, delay, error)


def _is_final(exc: TMSRejected) -> bool:
    """False when asking again could end differently: a wrong key gets fixed, an unknown outcome gets checked."""
    return not isinstance(exc, TMSAuthError) and not exc.outcome_unknown


def _booking(operation: TMSOperation) -> tuple[date, Slot]:
    return date.fromisoformat(operation.params["date"]), Slot(operation.params["slot"])


def _is_done(operation: TMSOperation, shipment: ShipmentState) -> bool:
    """Whether the shipment already shows what this operation asks for."""
    match operation.kind:
        case "address":
            there = shipment.address.model_dump()
            return (there | {"landmark": there["landmark"] or None}) == {"landmark": None} | operation.params
        case "payment_mode":
            return shipment.payment_mode != "COD" and shipment.payment_link is not None
        case "reattempt":
            booked = shipment.next_attempt
            return (
                shipment.status == "REATTEMPT_SCHEDULED"
                and booked is not None
                and (booked.date, booked.slot) == _booking(operation)
            )
        case "rto":
            return shipment.status == "RTO_CONFIRMED"
    return shipment.opted_out


def _blocker(operation: TMSOperation, shipment: ShipmentState, now: datetime) -> str | None:
    """Why this write must not be sent. The TMS itself accepts a second booking, even after RTO."""
    if operation.kind == "opt_out":
        return None
    if shipment.status != "NDR":
        return "shipment_not_open"
    if shipment.opted_out:
        return "opted_out"
    if operation.kind == "reattempt":
        return slot_problem(*_booking(operation), now)  # the slot can pass while the TMS is down
    return None
