"""Runs the conversations: opens them, answers, reminds once, and reports what the TMS confirmed.

Customer messages are saved by the API and answered here, one conversation at a time. A crash
leaves the message unanswered, so it is simply picked up again. Every step can be repeated.
"""

import asyncio
import logging
import secrets
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from api.cases import service
from api.cases.models import OptOut, RescueCase
from api.cases.schemas import Resolution, ResolutionBody
from api.cases.writer import Writer
from api.conversations import flow, wording
from api.conversations.control import ControlChanged, assistant_may_act, said_stop
from api.conversations.flow import Said, State, Turn
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.privacy import make_safe, may_hold_address, read_address
from api.ndrs.models import NDREvent
from core.db import Sessions
from integrations.ai.sarvam import MODEL, Intent, SarvamClient, Usage
from integrations.tms.client import TMSClient, TMSError
from integrations.tms.models import Slot

log = logging.getLogger(__name__)

CHECK_EVERY = 3.0
MAX_PARALLEL = 5
OPEN_WITHIN = timedelta(hours=6)  # older failed attempts are left to operations
REMIND_AFTER = timedelta(minutes=45)
HAND_OVER_AFTER = timedelta(minutes=90)
TMS_RETRY = timedelta(seconds=30)
MAX_AI_CALLS = 40  # per conversation, so one chat cannot run up a bill

_resolution: TypeAdapter[Resolution] = TypeAdapter(ResolutionBody)

# What the AI is told the customer was asked. Never the real message: it can hold an address.
ASKED = {
    "asking": "what they want to do about the failed delivery",
    "slot": "which day and time to deliver",
    "confirm": "to say yes or no to a summary of their choice",
    "writing": "nothing, their choice is being processed",
    "done": "nothing, their request is complete",
}


class CannotOpen(Exception):
    """The customer must not or need not be contacted. The code is safe to show."""


async def open_conversation(session: AsyncSession, ndr: NDREvent, now: datetime) -> str:
    """Start the chat, or return the existing one. Returns its token."""
    existing = await session.scalar(select(Conversation.token).where(Conversation.ndr_event_id == ndr.id))
    if existing:
        return existing
    if await service.is_opted_out(session, ndr.tenant_id, ndr.phone):
        raise CannotOpen("opted_out")
    if await service.newer_ndr_exists(session, ndr):
        raise CannotOpen("newer_ndr_exists")
    if await session.scalar(select(exists().where(RescueCase.ndr_event_id == ndr.id))):
        raise CannotOpen("already_handled")

    language = ndr.preferred_language if ndr.preferred_language in wording.LANGUAGES else "en"
    token = secrets.token_urlsafe(24)
    conversation_id = await session.scalar(
        insert(Conversation)
        .values(
            tenant_id=ndr.tenant_id,
            ndr_event_id=ndr.id,
            token=token,
            language=language,
            stage="asking",
            draft={},
            opened_at=now,
            last_activity_at=now,
        )
        .on_conflict_do_nothing(index_elements=["ndr_event_id"])
        .returning(Conversation.id)
    )
    if conversation_id is None:  # opened by someone else just now
        return str(
            await session.scalar(select(Conversation.token).where(Conversation.ndr_event_id == ndr.id))
        )
    _say(session, conversation_id, wording.say("opening", language, brand=ndr.brand), now)
    return token


class Agent:
    """Run one per database, like the Writer."""

    def __init__(
        self,
        tms: TMSClient,
        sessions: Sessions,
        tenant_id: str,
        writer: Writer,
        ai: SarvamClient | None,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._tms = tms
        self._sessions = sessions
        self._tenant_id = tenant_id
        self._writer = writer
        self._ai = ai
        self._now = now
        self._wake = asyncio.Event()
        self._running: dict[int, asyncio.Task[None]] = {}
        self._parallel = asyncio.Semaphore(MAX_PARALLEL)

    def nudge(self) -> None:
        self._wake.set()

    async def run_forever(self) -> None:
        try:
            while True:
                self._wake.clear()
                for step in (self._start_replies, self.report_outcomes, self.follow_up, self.open_new):
                    try:
                        await step()
                    except Exception as exc:  # noqa: BLE001 - one failing step must not stop the others
                        # Type only: database errors can contain customer data.
                        log.error("Conversations, %s failed: %s", step.__name__, type(exc).__name__)
                try:
                    await asyncio.wait_for(self._wake.wait(), CHECK_EVERY)
                except TimeoutError:
                    pass
        finally:
            tasks = list(self._running.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def answer_due(self) -> None:
        """Answer every message that is waiting, and wait for it."""
        await self._start_replies()
        await asyncio.gather(*self._running.values())

    # Opening

    async def open_new(self) -> None:
        """Contact the customer of every fresh NDR."""
        now = self._now()
        newer = aliased(NDREvent)
        async with self._sessions() as session:
            fresh = list(
                await session.scalars(
                    select(NDREvent)
                    .where(
                        NDREvent.tenant_id == self._tenant_id,
                        NDREvent.attempted_at >= now - OPEN_WITHIN,
                        ~exists().where(Conversation.ndr_event_id == NDREvent.id),
                        ~exists().where(RescueCase.ndr_event_id == NDREvent.id),
                        ~exists().where(OptOut.tenant_id == self._tenant_id, OptOut.phone == NDREvent.phone),
                        ~exists().where(
                            newer.tenant_id == NDREvent.tenant_id,
                            newer.awb == NDREvent.awb,
                            newer.attempted_at > NDREvent.attempted_at,
                        ),
                    )
                    .order_by(NDREvent.attempted_at)
                    .limit(200)
                )
            )
        for ndr in fresh:
            async with self._sessions.begin() as session:
                try:
                    await open_conversation(session, ndr, now)
                except CannotOpen:
                    pass  # changed since the query
        if fresh:
            log.info("Opened %d conversations", len(fresh))

    # Silence

    async def follow_up(self) -> None:
        """One reminder, then operations. The customer is not told about the handover."""
        now = self._now()
        waiting = (
            Conversation.tenant_id == self._tenant_id,
            Conversation.stage.in_(flow.WAITING),
            Conversation.retry_at.is_(None),
            Conversation.owner.is_(None),
            ~exists().where(Message.conversation_id == Conversation.id, ~Message.handled),
            ~exists().where(
                RescueCase.ndr_event_id == Conversation.ndr_event_id, RescueCase.status != "open"
            ),
        )
        async with self._sessions() as session:
            quiet = list(
                await session.execute(
                    select(Conversation, NDREvent.ndr_id)
                    .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
                    .where(
                        *waiting,
                        Conversation.last_activity_at <= now - HAND_OVER_AFTER,
                        Conversation.reminded_at <= now - (HAND_OVER_AFTER - REMIND_AFTER),
                    )
                )
            )
            unreminded = list(
                await session.scalars(
                    select(Conversation.id).where(
                        *waiting,
                        Conversation.last_activity_at <= now - REMIND_AFTER,
                        Conversation.reminded_at.is_(None),
                    )
                )
            )
        for silent, ndr_id in quiet:
            try:
                await service.hand_over(
                    self._sessions, self._tenant_id, ndr_id, "no_reply", guard=_wait_for_team(silent)
                )
            except ControlChanged:
                continue
        for conversation_id in unreminded:
            async with self._sessions.begin() as session:
                chat, ndr = await _lock(session, conversation_id)
                if chat.reminded_at or chat.owner is not None:
                    continue
                chat.reminded_at = now
                if await self._may_speak(session, chat, ndr):
                    _say(session, chat.id, wording.say("reminder", chat.language, brand=ndr.brand), now)

    # Outcomes

    async def report_outcomes(self) -> None:
        """Tell the customer only what the TMS has confirmed."""
        async with self._sessions() as session:
            finished = list(
                await session.execute(
                    select(Conversation.id, NDREvent.awb, RescueCase.status, RescueCase.resolution)
                    .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
                    .join(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
                    .where(
                        Conversation.tenant_id == self._tenant_id,
                        Conversation.stage.in_((*flow.WAITING, "writing")),
                        RescueCase.status.in_(("resolved", "operations")),
                    )
                )
            )
        for conversation_id, awb, status, resolution in finished:
            link = None
            if status == "resolved" and resolution and resolution["type"] == "pay_online":
                try:
                    link = (await self._tms.get_shipment(awb)).payment_link
                except TMSError:
                    continue  # the next check tries again
            async with self._sessions.begin() as session:
                chat, ndr = await _lock(session, conversation_id)
                if chat.stage not in (*flow.WAITING, "writing"):
                    continue
                chat.stage = "done" if status == "resolved" else "team"
                chat.retry_at = None
                if not await self._may_speak(session, chat, ndr):
                    continue
                for text in _outcome(status, resolution, link, chat.language):
                    _say(session, chat.id, text, self._now())

    # Answering

    async def _start_replies(self) -> None:
        async with self._sessions() as session:
            due = list(
                await session.scalars(
                    select(Conversation.id)
                    .join(Message, Message.conversation_id == Conversation.id)
                    .where(
                        Conversation.tenant_id == self._tenant_id,
                        ~Message.handled,
                        func.coalesce(Conversation.retry_at, self._now()) <= self._now(),
                    )
                    .distinct()
                )
            )
        for conversation_id in due:
            if conversation_id not in self._running:
                self._running[conversation_id] = asyncio.create_task(self._run(conversation_id))

    async def _run(self, conversation_id: int) -> None:
        try:
            async with self._parallel:
                while await self._answer(conversation_id):
                    pass
        except TMSError as exc:
            await self._wait_for_tms(conversation_id)
            log.warning("Conversation %d waits for the TMS: %s", conversation_id, exc)
        except Exception as exc:  # noqa: BLE001 - it stays unanswered, so a later check picks it up
            log.error("Conversation %d failed: %s", conversation_id, type(exc).__name__)
        finally:
            del self._running[conversation_id]

    async def _answer(self, conversation_id: int) -> bool:
        """Handle the oldest waiting messages. Returns False when there are none left."""
        async with self._sessions() as session:
            chat = await session.get_one(Conversation, conversation_id)
            ndr = await session.get_one(NDREvent, chat.ndr_event_id)
            waiting = await _waiting(session, conversation_id)
            last_said = await session.scalar(
                select(func.max(Message.id)).where(
                    Message.conversation_id == conversation_id, Message.sender != "customer"
                )
            )
            case_status = await session.scalar(
                select(RescueCase.status).where(RescueCase.ndr_event_id == ndr.id)
            )
            opted_out = await service.is_opted_out(session, self._tenant_id, ndr.phone)
        if not waiting:
            return False

        state = State(chat.stage, dict(chat.draft), chat.misses)

        def answers_last_question(batch: list[Message]) -> bool:
            """False when the message was sent before our question, as with a double click.

            While waiting for the TMS our last message was not a question, so it does not count.
            """
            return chat.retry_at is not None or batch[-1].id > (last_said or 0)

        if state.stage != "stopped" and any(said_stop(message) for message in waiting):
            # Nothing may be sent after STOP. A yes that came just before it still counts.
            before = _until_stop(waiting)
            agreed = len(before) == 1 and _simple(before[0]) is Intent.YES
            if (
                state.stage == "confirm"
                and agreed
                and case_status in (None, "open")
                and answers_last_question(before)
            ):
                try:
                    await self._submit(chat, ndr, state.draft)
                except (service.NotAllowed, TMSError, ControlChanged):  # STOP must not wait for this
                    await service.hand_over(
                        self._sessions, self._tenant_id, ndr.ndr_id, "stopped_before_saved"
                    )
            turn = flow.respond(state, Said(Intent.STOP), self._now())
            return await self._apply(chat, ndr, waiting, turn, chat.language)

        if (
            opted_out
            or chat.owner is not None
            or case_status == "operations"
            or state.stage in ("team", "stopped")
        ):
            return await self._apply(
                chat, ndr, waiting, Turn(state), chat.language
            )  # a person takes it from here

        # Texts sent in a row are read together. A button is always handled alone.
        batch = _first_batch(waiting)
        in_time = answers_last_question(batch)
        if not in_time and batch[0].action is not None:
            return await self._apply(chat, ndr, batch, Turn(state), chat.language)  # a repeated click
        said, language = await self._understand(chat, ndr, state, batch)
        if case_status in ("writing", "resolved") and state.stage in flow.WAITING:
            state.stage = "writing"  # someone recorded a choice on the case meanwhile
        turn = flow.respond(state, said, self._now()) if said else _use_buttons(state)

        if turn.effect == "submit" and not in_time:
            turn = Turn(state)  # they had not seen the summary yet, so it still needs a yes

        if turn.state.stage == "confirm" and turn.state.draft["type"] == "correct_address":
            turn = await self._check_pincode(turn)
        return await self._apply(chat, ndr, batch, turn, language, said.intent if said else None)

    async def _understand(
        self, chat: Conversation, ndr: NDREvent, state: State, batch: list[Message]
    ) -> tuple[Said | None, str]:
        """What the messages mean. None when only the AI could tell and it is not available."""
        if batch[0].action is not None:
            return _from_action(batch[0].action), chat.language
        text = "\n".join(message.body for message in batch)
        language = flow.language_of(text, chat.language)

        if state.stage == "confirm" and (answer := flow.yes_or_no(text)):
            return Said(answer), language
        if state.stage == "address" or may_hold_address(text, ndr.address_line1):
            parts = read_address(text)
            missing = [part for part in flow.ADDRESS_PARTS if part not in state.draft]
            if not parts and state.stage == "address":
                if missing != ["landmark"]:
                    return Said(Intent.UNCLEAR), language
                parts = {"landmark": text.replace("\n", " ").strip()}
            return Said(Intent.FIX_ADDRESS, address=parts), language

        safe = make_safe(text, known_address=ndr.address_line1, customer_name=ndr.customer_name)
        if safe is None or self._ai is None:
            return None, language
        async with self._sessions() as session:
            calls = await session.scalar(
                select(func.count()).select_from(LLMCall).where(LLMCall.conversation_id == chat.id)
            )
        if (calls or 0) >= MAX_AI_CALLS:
            return Said(Intent.HUMAN), language
        reading, usage = await self._ai.read(safe, ASKED.get(state.stage, ASKED["asking"]))
        await self._record(chat.id, usage)
        if reading is None:
            return None, language
        language = flow.language_from_ai(text, language, reading.language)
        return flow.from_reading(reading, self._now()), language

    async def _check_pincode(self, turn: Turn) -> Turn:
        """Before the customer confirms an address, not after."""
        draft = turn.state.draft
        if draft.get("checked_pincode") == draft["pincode"]:
            return turn
        try:
            await service.check_pincode(self._tms, draft["pincode"])
        except service.NotAllowed:
            del draft["pincode"]
            return Turn(State("address", draft), [("bad_pincode", {})])
        draft["checked_pincode"] = draft["pincode"]
        return turn

    async def _submit(self, chat: Conversation, ndr: NDREvent, draft: dict[str, Any]) -> None:
        wanted = {key: value for key, value in draft.items() if key != "checked_pincode"}
        if wanted["type"] == "return_to_origin":
            wanted["confirmed"] = True
        await service.choose_resolution(
            self._sessions,
            self._tms,
            self._tenant_id,
            ndr.ndr_id,
            _resolution.validate_python(wanted),
            actor="customer",
            now=self._now(),
            guard=assistant_may_act(chat),
        )
        self._writer.nudge()

    async def _apply(
        self,
        chat: Conversation,
        ndr: NDREvent,
        handled: list[Message],
        turn: Turn,
        language: str,
        intent: Intent | None = None,
    ) -> bool:
        """Do what was decided, then save the new state and the replies together.

        The effects can be repeated safely, so a crash in between only repeats them. If control of
        the chat changed since `chat` was read, everything but STOP is dropped, and the messages
        are looked at again.
        """
        async with self._sessions() as session:
            newer = await _waiting(session, chat.id, after=handled[-1].id)
        if turn.effect != "opt_out" and any(said_stop(message) for message in newer):
            return True  # STOP arrived while we were thinking, so start over with it

        if turn.effect == "submit":
            try:
                await self._submit(chat, ndr, turn.state.draft)
            except ControlChanged:
                return True
            except service.NotAllowed as exc:
                turn = _not_allowed(turn.state, exc.code, self._now())
        if turn.effect == "hand_over":
            try:
                await service.hand_over(
                    self._sessions, self._tenant_id, ndr.ndr_id, turn.reason, guard=assistant_may_act(chat)
                )
            except ControlChanged:
                return True
        if turn.effect == "opt_out":
            intent = Intent.STOP
            await service.opt_out(
                self._sessions, self._tenant_id, ndr.ndr_id, actor="customer", now=self._now()
            )
            self._writer.nudge()

        now = self._now()
        async with self._sessions.begin() as session:
            stored, _ = await _lock(session, chat.id)
            if stored.control_epoch != chat.control_epoch and turn.effect != "opt_out":
                return True
            # The confirmation of STOP is the only message allowed after it.
            may_speak = await self._may_speak(session, stored, ndr, after_stop=turn.effect == "opt_out")
            stored.stage, stored.draft = turn.state.stage, turn.state.draft
            stored.misses, stored.language, stored.retry_at = turn.state.misses, language, None
            await session.execute(
                update(Message)
                .where(Message.id.in_([m.id for m in handled]))
                .values(handled=True, intent=intent)
            )
            if may_speak:
                for key, values in turn.replies:
                    _say(session, chat.id, _render(key, values, turn.state.draft, ndr, language), now)
        return True

    async def _wait_for_tms(self, conversation_id: int) -> None:
        """Leave the message waiting, and tell the customer once that it takes longer."""
        async with self._sessions.begin() as session:
            chat, ndr = await _lock(session, conversation_id)
            if chat.owner is not None:
                return  # taken over meanwhile, so nothing waits for the TMS any more
            if chat.retry_at is None and await self._may_speak(session, chat, ndr):
                _say(session, chat.id, wording.say("one_moment", chat.language), self._now())
            chat.retry_at = self._now() + TMS_RETRY

    async def _may_speak(
        self, session: AsyncSession, chat: Conversation, ndr: NDREvent, *, after_stop: bool = False
    ) -> bool:
        """Asked before every automatic message, with the conversation locked until it is saved."""
        if chat.owner is not None:
            return False
        return after_stop or not await service.is_opted_out(session, self._tenant_id, ndr.phone)

    async def _record(self, conversation_id: int, usage: Usage) -> None:
        async with self._sessions.begin() as session:
            session.add(
                LLMCall(
                    conversation_id=conversation_id,
                    model=MODEL,
                    ok=usage.ok,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cost_inr=usage.cost_inr,
                    milliseconds=usage.milliseconds,
                )
            )


async def _lock(session: AsyncSession, conversation_id: int) -> tuple[Conversation, NDREvent]:
    chat = await session.get_one(Conversation, conversation_id, with_for_update=True)
    return chat, await session.get_one(NDREvent, chat.ndr_event_id)


def _wait_for_team(chat: Conversation) -> service.Guard:
    async def check(session: AsyncSession) -> None:
        await assistant_may_act(chat)(session)
        stored = await session.get_one(Conversation, chat.id)
        if stored.last_activity_at != chat.last_activity_at:
            raise ControlChanged  # the customer wrote just now
        stored.stage = "team"

    return check


async def _waiting(session: AsyncSession, conversation_id: int, after: int = 0) -> list[Message]:
    return list(
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id, ~Message.handled, Message.id > after)
            .order_by(Message.id)
        )
    )


def _say(session: AsyncSession, conversation_id: int, text: str, now: datetime) -> None:
    session.add(Message(conversation_id=conversation_id, sender="bot", body=text, handled=True, at=now))


def _until_stop(messages: Iterable[Message]) -> list[Message]:
    before = []
    for message in messages:
        if said_stop(message):
            break
        before.append(message)
    return before


def _first_batch(messages: list[Message]) -> list[Message]:
    if messages[0].action is not None:
        return messages[:1]
    batch = []
    for message in messages:
        if message.action is not None:
            break
        batch.append(message)
    return batch


def _simple(message: Message) -> Intent | None:
    if message.action is not None:
        return _from_action(message.action).intent
    return flow.yes_or_no(message.body)


def _from_action(action: dict[str, Any]) -> Said:
    """Buttons and forms, already validated by the API."""
    match action["type"]:
        case "choice":
            return Said(
                {
                    "reschedule": Intent.CHOOSE_SLOT,
                    "correct_address": Intent.FIX_ADDRESS,
                    "pay_online": Intent.PAY_ONLINE,
                    "no_longer_wants": Intent.NO_LONGER_WANTS,
                    "did_not_order": Intent.DID_NOT_ORDER,
                    "human": Intent.HUMAN,
                    "yes": Intent.YES,
                    "no": Intent.NO,
                }[action["value"]]
            )
        case "slot":
            return Said(Intent.CHOOSE_SLOT, date.fromisoformat(action["date"]), Slot(action["slot"]))
    return Said(Intent.FIX_ADDRESS, address={part: action[part] for part in flow.ADDRESS_PARTS})


def _use_buttons(state: State) -> Turn:
    """The AI is unavailable. That is not the customer's fault, so it does not count as a miss."""
    return Turn(state, [("already_done" if state.stage in ("writing", "done") else "ask_again", {})])


def _not_allowed(state: State, code: str, now: datetime) -> Turn:
    """The choice was refused at the last moment."""
    if code in ("slot_passed", "date_in_past"):
        return flow.advance(dict(state.draft), now)
    if code.startswith("pincode"):
        draft = {key: value for key, value in state.draft.items() if key != "pincode"}
        return Turn(State("address", draft), [("bad_pincode", {})])
    return Turn(State("team", state.draft), [("handed_over", {})], "hand_over", code)


def _render(key: str, values: dict[str, Any], draft: dict[str, Any], ndr: NDREvent, language: str) -> str:
    texts = {"brand": ndr.brand}
    if "day" in values:
        texts["day"] = wording.day_name(values["day"], language)
    if "missing" in values:
        texts["missing"] = ", ".join(wording.label(part, language) for part in values["missing"])
    if "date" in draft and "slot" in draft:
        texts["when"] = wording.when(date.fromisoformat(draft["date"]), draft["slot"], language)
    if all(part in draft for part in flow.ADDRESS_PARTS):
        texts["address"] = ", ".join(draft[part] for part in flow.ADDRESS_PARTS)
    return wording.say(key, language, **texts)


def _outcome(status: str, resolution: dict[str, Any] | None, link: str | None, language: str) -> list[str]:
    if status == "operations" or resolution is None:
        return [wording.say("handed_over", language)]
    if resolution["type"] == "return_to_origin":
        return [wording.say("returned", language)]
    slot = wording.when(date.fromisoformat(resolution["date"]), resolution["slot"], language)
    texts = [wording.say("booked", language, when=slot)]
    if link:
        texts.append(wording.say("pay_here", language, link=link))
    return texts
