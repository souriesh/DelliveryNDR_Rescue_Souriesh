"""Finds out what happened to booked deliveries, by reading each shipment after its slot has passed.

The TMS documents no status for a delivered parcel, and none has been seen. Whatever it reports is
stored as it is, and only the statuses set in TMS_DELIVERED_STATUSES count as delivered.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import RescueCase, TMSOperation
from api.cases.rules import IST, SLOT_ENDS
from api.ndrs.models import NDREvent
from api.operations.models import ShipmentCheck
from core.db import Sessions
from integrations.tms.client import TMSClient, TMSError
from integrations.tms.models import Shipment, Slot

log = logging.getLogger(__name__)

RETURNED = "RTO_CONFIRMED"
KNOWN_STATUSES = {"NDR", "REATTEMPT_SCHEDULED", RETURNED}

ROUND_EVERY = 300.0
PER_ROUND = 10  # about 2 calls a minute, out of the 20 that background work may use
CHECK_AGAIN = timedelta(hours=1)
GIVE_UP = timedelta(days=7)


def slot_end(params: dict[str, str]) -> datetime:
    """When the slot of a saved reattempt is over."""
    return datetime.combine(date.fromisoformat(params["date"]), SLOT_ENDS[Slot(params["slot"])], IST)


class OutcomeTracker:
    def __init__(
        self,
        tms: TMSClient,
        sessions: Sessions,
        tenant_id: str,
        delivered: frozenset[str],
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._tms = tms
        self._sessions = sessions
        self._tenant_id = tenant_id
        self._final = delivered | {RETURNED}
        self._now = now

    async def run_forever(self) -> None:
        while True:
            try:
                await self.check_due()
            except Exception as exc:  # noqa: BLE001 - keep going, for example when the database restarts
                log.error("Checking outcomes failed: %s", type(exc).__name__)
            await asyncio.sleep(ROUND_EVERY)

    async def check_due(self) -> None:
        now = self._now()
        async with self._sessions() as session:
            booked = await session.execute(
                select(NDREvent.awb, TMSOperation.params, ShipmentCheck.status, ShipmentCheck.checked_at)
                .select_from(TMSOperation)
                .join(RescueCase, RescueCase.id == TMSOperation.case_id)
                .join(NDREvent, NDREvent.id == RescueCase.ndr_event_id)
                .outerjoin(
                    ShipmentCheck,
                    and_(ShipmentCheck.tenant_id == RescueCase.tenant_id, ShipmentCheck.awb == NDREvent.awb),
                )
                .where(
                    RescueCase.tenant_id == self._tenant_id,
                    TMSOperation.kind == "reattempt",
                    TMSOperation.status == "succeeded",
                )
                .order_by(ShipmentCheck.checked_at.nulls_first(), TMSOperation.id)
            )
        due: list[str] = []
        for awb, params, status, checked_at in booked:
            over = slot_end(params)
            if (
                over <= now < over + GIVE_UP
                and status not in self._final
                and (checked_at is None or checked_at <= now - CHECK_AGAIN)
                and awb not in due
            ):
                due.append(awb)
        for awb in due[:PER_ROUND]:
            try:
                shipment = await self._tms.get_shipment(awb, background=True)
            except TMSError as exc:
                log.warning("Outcome check stopped: %s", exc)
                return  # the next round tries again
            async with self._sessions.begin() as session:
                await save_check(session, self._tenant_id, shipment, now)


async def save_check(session: AsyncSession, tenant_id: str, shipment: Shipment, now: datetime) -> None:
    values = {
        "tenant_id": tenant_id,
        "awb": shipment.awb,
        "status": shipment.status,
        "status_since": now,
        "events": [event.event for event in shipment.timeline],
        "checked_at": now,
    }
    statement = insert(ShipmentCheck).values(values)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=["tenant_id", "awb"],
            set_={
                "status": statement.excluded.status,
                "status_since": case(
                    (ShipmentCheck.status == statement.excluded.status, ShipmentCheck.status_since),
                    else_=statement.excluded.status_since,
                ),
                "events": statement.excluded.events,
                "checked_at": statement.excluded.checked_at,
            },
        )
    )
