"""Lets an outside test suite play customers against its own TMS tenant.

The conversations run through the same Agent and Writer as real ones. Only the TMS key and the tenant
name differ, so nothing here shows up in the console or its numbers.
"""

import asyncio
import hashlib
import logging
import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr
from sqlalchemy import Select, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.cases.models import RescueCase, TMSOperation
from api.cases.writer import Writer
from api.conversations import flow
from api.conversations.agent import Agent, open_conversation
from api.conversations.models import Conversation, Message
from api.ndrs.models import IngestionRun, NDREvent
from api.ndrs.service import ingest_records
from core.db import Sessions
from integrations.ai.sarvam import SarvamClient
from integrations.tms.client import TMSClient

log = logging.getLogger(__name__)

ANSWER_WITHIN = 170.0  # then the replies so far are returned. The work goes on.
GIVE_UP_AFTER = 900.0
LOOK_AGAIN = 0.5
RETRY = 3.0  # the test is waiting, so sooner than for real customers
FORGET_AFTER = 3600.0
MAX_KEYS = 100


class CannotStart(Exception):
    """The code is safe to show."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


class Tester:
    """Everything that belongs to one TMS key. One per key, because the rate limit is counted per key."""

    def __init__(self, tms: TMSClient, sessions: Sessions, tenant_id: str, ai: SarvamClient | None) -> None:
        self.tms = tms
        self.tenant_id = tenant_id
        self.used_at = time.monotonic()
        self.tasks: set[asyncio.Task[None]] = set()
        self._sessions = sessions
        self._writer = Writer(tms, sessions, tenant_id, first_retry=RETRY)
        self._agent = Agent(tms, sessions, tenant_id, self._writer, ai, tms_retry=timedelta(seconds=RETRY))

    async def start(self, awb: str) -> tuple[str, list[str]]:
        """Open the chat for the latest NDR of a shipment, or return the one it already has."""
        records = (await self.tms.find_ndrs(awb)).data
        if not records:
            raise CannotStart(404, "unknown_awb")
        closed = {r.get("ndr_id") for r in records if isinstance(r, dict) and r.get("status") == "closed"}
        async with self._sessions.begin() as session:
            run = IngestionRun(
                tenant_id=self.tenant_id, kind="awb", status="completed", finished_at=func.now()
            )
            session.add(run)
            await session.flush()
            await ingest_records(session, records, tenant_id=self.tenant_id, run_id=run.id)
            ndr = await session.scalar(
                select(NDREvent)
                .where(NDREvent.tenant_id == self.tenant_id, NDREvent.awb == awb)
                .order_by(NDREvent.attempted_at.desc(), NDREvent.id.desc())
                .limit(1)
            )
            if ndr is None:
                raise CannotStart(422, "ndr_not_usable")
            opened = await session.scalar(select(exists().where(Conversation.ndr_event_id == ndr.id)))
            if not opened and ndr.ndr_id in closed:
                raise CannotStart(409, "ndr_closed")
            token = await open_conversation(session, ndr, datetime.now(UTC))
            chat_id = await session.scalar(select(Conversation.id).where(Conversation.token == token))
            assert chat_id is not None
            last = await session.scalar(
                select(func.max(Message.id)).where(
                    Message.conversation_id == chat_id, Message.sender == "customer"
                )
            )
            return token, await _replies(session, chat_id, after=last or 0)

    async def deliver(self, chat_id: int, text: str) -> list[str]:
        """Save one customer message, and wait until everything it leads to has happened."""
        now = datetime.now(UTC)
        async with self._sessions.begin() as session:
            chat = await session.get_one(Conversation, chat_id, with_for_update=True)
            chat.last_activity_at = now
            if flow.is_stop(text):
                chat.retry_at = None  # STOP does not wait for a slow TMS
            message = Message(conversation_id=chat_id, sender="customer", body=text, handled=False, at=now)
            session.add(message)
            await session.flush()
            message_id = message.id
        # A task of its own, so a caller that hangs up does not stop a booking halfway.
        task = asyncio.create_task(self._finish(chat_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        await asyncio.wait({task}, timeout=ANSWER_WITHIN)
        async with self._sessions() as session:
            return await _replies(session, chat_id, after=message_id)

    async def _finish(self, chat_id: int) -> None:
        deadline = time.monotonic() + GIVE_UP_AFTER
        while time.monotonic() < deadline:
            try:
                await self._agent.answer_due(only=chat_id)
                async with self._sessions() as session:
                    case_id = await session.scalar(_case_of(chat_id))
                if case_id is not None:
                    await self._writer.run_due(only=case_id)
                    await self._agent.report_outcomes()
                async with self._sessions() as session:
                    if await _settled(session, chat_id):
                        return
            except Exception as exc:  # noqa: BLE001 - try again, for example when the database restarts
                log.error("Test conversation %d: %s", chat_id, type(exc).__name__)
            await asyncio.sleep(LOOK_AGAIN)
        log.warning("Test conversation %d was given up", chat_id)


class Evaluations:
    """Keys are kept in memory only. After a restart a test has to start its conversation again."""

    def __init__(
        self,
        base_url: str,
        sessions: Sessions,
        ai: SarvamClient | None,
        *,
        shared: tuple[SecretStr, TMSClient] | None = None,
        connect: Callable[[str, SecretStr], TMSClient] = TMSClient,
    ) -> None:
        self._base_url = base_url
        self._sessions = sessions
        self._ai = ai
        self._shared = shared  # our own key and its client, which already counts the calls of that key
        self._connect = connect
        self._testers: dict[str, Tester] = {}

    async def start(self, awb: str, key: SecretStr) -> tuple[str, list[str]]:
        tester = await self._tester_for(key)
        tester.used_at = time.monotonic()
        return await tester.start(awb)

    async def deliver(self, token: str, text: str) -> list[str]:
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(Conversation.id, Conversation.tenant_id).where(
                        Conversation.token == token, Conversation.tenant_id.startswith("eval-")
                    )
                )
            ).one_or_none()
        if row is None:
            raise CannotStart(404, "unknown_conversation")
        tester = self._testers.get(row.tenant_id)
        if tester is None:
            raise CannotStart(409, "start_again")
        tester.used_at = time.monotonic()
        return await tester.deliver(row.id, text)

    async def _tester_for(self, key: SecretStr) -> Tester:
        value = key.get_secret_value()
        # A hash, so the key itself is never stored.
        tenant_id = "eval-" + hashlib.sha256(value.encode()).hexdigest()[:32]
        if tester := self._testers.get(tenant_id):
            return tester
        now = time.monotonic()
        idle = [t for t in self._testers.values() if not t.tasks and t.used_at < now - FORGET_AFTER]
        for old in idle:
            del self._testers[old.tenant_id]
        if len(self._testers) >= MAX_KEYS:
            raise CannotStart(503, "too_many_keys")
        if self._shared and secrets.compare_digest(self._shared[0].get_secret_value(), value):
            tms = self._shared[1]
        else:
            tms = self._connect(self._base_url, key)
        # No await since the lookup above, so one key never gets two rate limits.
        tester = self._testers[tenant_id] = Tester(tms, self._sessions, tenant_id, self._ai)
        for old in idle:
            await self._close(old)
        return tester

    async def _close(self, tester: Tester) -> None:
        if self._shared is None or tester.tms is not self._shared[1]:
            await tester.tms.aclose()

    async def aclose(self) -> None:
        tasks = [task for tester in self._testers.values() for task in tester.tasks]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for tester in self._testers.values():
            await self._close(tester)


async def _replies(session: AsyncSession, chat_id: int, *, after: int) -> list[str]:
    return list(
        await session.scalars(
            select(Message.body)
            .where(Message.conversation_id == chat_id, Message.sender != "customer", Message.id > after)
            .order_by(Message.id)
        )
    )


def _case_of(chat_id: int) -> Select[int]:
    return (
        select(RescueCase.id)
        .join(Conversation, Conversation.ndr_event_id == RescueCase.ndr_event_id)
        .where(Conversation.id == chat_id)
    )


async def _settled(session: AsyncSession, chat_id: int) -> bool:
    """Nothing left to answer, to write to the TMS, or to tell the customer."""
    busy = await session.scalar(
        select(
            exists().where(Message.conversation_id == chat_id, ~Message.handled)
            | exists().where(TMSOperation.case_id.in_(_case_of(chat_id)), TMSOperation.status == "pending")
            | exists().where(Conversation.id == chat_id, Conversation.stage == "writing")
        )
    )
    return not busy
