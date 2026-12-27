"""Everything we stored about one shipment, in one list, oldest first.

It never holds what a message said, an address or a phone number.
"""

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import AuditEvent, RescueCase, TMSOperation
from api.conversations.models import Conversation, Message
from api.ndrs.models import NDREvent
from api.operations.models import ShipmentCheck
from api.operations.schemas import TimelineEvent

NOBODY = -1  # no row has this ID


async def load_timeline(session: AsyncSession, tenant_id: str, awb: str) -> list[TimelineEvent]:
    """Empty when we have no NDR for this shipment. It can have several, one for each failed attempt."""
    ndrs = list(
        await session.scalars(
            select(NDREvent)
            .where(NDREvent.tenant_id == tenant_id, NDREvent.awb == awb)
            .order_by(NDREvent.attempted_at, NDREvent.id)
        )
    )
    found: list[TimelineEvent] = []

    def add(
        at: datetime,
        actor: str,
        event: str,
        ndr_id: str | None,
        operator: str | None = None,
        **detail: str,
    ) -> None:
        found.append(
            TimelineEvent(at=at, actor=actor, event=event, ndr_id=ndr_id, operator=operator, detail=detail)
        )

    for ndr in ndrs:
        add(
            ndr.attempted_at,
            "courier",
            "delivery_failed",
            ndr.ndr_id,
            attempt=str(ndr.attempt_no),
            reason=ndr.reason_code,
        )
        add(ndr.received_at, "system", "ndr_received", ndr.ndr_id)
        chat = await session.scalar(select(Conversation).where(Conversation.ndr_event_id == ndr.id))
        case_id = await session.scalar(select(RescueCase.id).where(RescueCase.ndr_event_id == ndr.id))

        if chat:
            messages = await session.scalars(
                select(Message).where(Message.conversation_id == chat.id).order_by(Message.id)
            )
            reminder_at = chat.reminded_at
            for number, message in enumerate(messages):
                event = "message"
                if message.sender == "bot" and number == 0:
                    event = "chat_opened"
                elif message.sender == "bot" and message.at == reminder_at:
                    event, reminder_at = "reminder_sent", None  # there is only ever one
                understood = {"intent": message.intent} if message.intent else {}
                add(message.at, message.sender, event, ndr.ndr_id, message.operator, **understood)

        # Before the writes: a choice and its writes are saved at the same instant, and the choice came first.
        for entry in await session.scalars(
            select(AuditEvent)
            .where(
                or_(  # "== None" would mean IS NULL, and so match the events of other shipments
                    AuditEvent.case_id == (case_id or NOBODY),
                    AuditEvent.conversation_id == (chat.id if chat else NOBODY),
                )
            )
            .order_by(AuditEvent.id)
        ):
            add(entry.at, entry.actor, entry.event, ndr.ndr_id, entry.operator, **entry.detail)

        for action in await session.scalars(
            select(TMSOperation).where(TMSOperation.case_id == case_id).order_by(TMSOperation.id)
        ):
            add(action.created_at, "system", "tms_requested", ndr.ndr_id, operation=action.kind)
            if action.status == "cancelled" and action.finished_at:  # the other results are audit events
                add(action.finished_at, "system", "tms_cancelled", ndr.ndr_id, operation=action.kind)

    if ndrs:
        seen = await session.scalar(
            select(ShipmentCheck).where(ShipmentCheck.tenant_id == tenant_id, ShipmentCheck.awb == awb)
        )
        if seen:
            add(seen.status_since, "tms", "status_seen", None, status=seen.status)
    return sorted(found, key=lambda entry: entry.at)
