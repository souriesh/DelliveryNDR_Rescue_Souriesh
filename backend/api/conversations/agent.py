"""Runs the conversations: opens them, answers, reminds once, and reports what the TMS confirmed.

Customer messages are saved by the API and answered here, one conversation at a time. A crash
leaves the message unanswered, so it is simply picked up again. Every step can be repeated.
"""

import asyncio
import logging
import re
import secrets
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from api.brands.service import load_rules
from api.cases import service
from api.cases.models import OptOut, RescueCase, TMSOperation
from api.cases.rules import IST, available_slots
from api.cases.schemas import Resolution, ResolutionBody
from api.cases.writer import Writer
from api.conversations import addresses, flow, guard, wording
from api.conversations.control import ControlChanged, assistant_may_act, resume_after_silence, said_stop
from api.conversations.flow import Said, State, Turn
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.privacy import (
    gives_address,
    hide,
    make_safe,
    may_hold_address,
    read_address,
    says_something,
)
from api.ndrs.models import NDREvent
from core.brands import Brand
from core.db import Sessions
from integrations.ai.sarvam import MODEL, Intent, SafeText, SarvamClient, Usage
from integrations.tms.client import TMSClient, TMSError
from integrations.tms.models import Slot

log = logging.getLogger(__name__)

CHECK_EVERY = 3.0
MAX_PARALLEL = 5
OPEN_WITHIN = timedelta(hours=6)  # older failed attempts are left to operations
REMIND_AFTER = timedelta(minutes=45)
HAND_OVER_AFTER = timedelta(minutes=90)
TMS_RETRY = timedelta(seconds=30)
MAX_AI_CALLS = 100  # per conversation, so one chat cannot run up a bill

# Kept in the draft for the chat itself. They are not part of the choice.
NOTES = ("checked_pincode", "choose_day", "same_address", "landmark_asked")

_resolution: TypeAdapter[Resolution] = TypeAdapter(ResolutionBody)

# What the AI is told the customer was asked. Never the real message: it can hold an address.
ASKED = {
    "asking": "what they want to do about the failed delivery",
    "slot": "which day and time to deliver",
    "address": "their correct address: house number and street, landmark and pincode",
    "pincode": "the pincode, or a landmark near the address we have. A landmark is optional",
    "confirm": "to say yes or no to a summary of their choice",
    "confirm_stop": "whether we should stop sending them messages",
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

    rules = await load_rules(session, ndr.tenant_id, ndr.brand)
    language = rules.language(ndr.preferred_language)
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
    opening = wording.for_brand(wording.opening(ndr.reason_code, ndr.payment_mode), rules)
    words = wording.brand_words(rules, language)
    _say(session, conversation_id, wording.say(opening, language, brand=ndr.brand, **words), now)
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
        tms_retry: timedelta = TMS_RETRY,
    ) -> None:
        self._tms = tms
        self._sessions = sessions
        self._tenant_id = tenant_id
        self._writer = writer
        self._ai = ai
        self._now = now
        self._tms_retry = tms_retry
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

    async def answer_due(self, only: int | None = None) -> None:
        """Answer every message that is waiting, and wait for it, or only for one conversation."""
        await self._start_replies()
        if tasks := [task for chat_id, task in self._running.items() if only in (None, chat_id)]:
            await asyncio.wait(tasks)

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
        """One reminder, then operations. The customer is not told about the handover.

        Nobody is reminded of the question whether to stop: they may have meant it.
        """
        now = self._now()
        waiting = (
            Conversation.tenant_id == self._tenant_id,
            Conversation.stage.in_((*flow.WAITING, "confirm_stop")),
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
                        or_(
                            Conversation.stage == "confirm_stop",
                            Conversation.reminded_at <= now - (HAND_OVER_AFTER - REMIND_AFTER),
                        ),
                    )
                )
            )
            unreminded = list(
                await session.scalars(
                    select(Conversation.id).where(
                        *waiting,
                        Conversation.last_activity_at <= now - REMIND_AFTER,
                        Conversation.reminded_at.is_(None),
                        Conversation.stage != "confirm_stop",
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
                if chat.reminded_at or chat.owner is not None or chat.stage == "confirm_stop":
                    continue
                chat.reminded_at = now
                if await self._may_speak(session, chat, ndr):
                    rules = await load_rules(session, self._tenant_id, ndr.brand)
                    reminder = wording.for_brand("reminder", rules)
                    _say(session, chat.id, wording.say(reminder, chat.language, brand=ndr.brand), now)

    # Outcomes

    async def report_outcomes(self) -> None:
        """Tell the customer only what the TMS has confirmed."""
        async with self._sessions() as session:
            finished = list(
                await session.execute(
                    select(
                        Conversation.id,
                        NDREvent.awb,
                        RescueCase.status,
                        RescueCase.resolution,
                        exists()
                        .where(
                            TMSOperation.case_id == RescueCase.id,
                            TMSOperation.kind == "payment_mode",
                            TMSOperation.status == "succeeded",
                        )
                        .correlate(RescueCase),
                    )
                    .join(NDREvent, NDREvent.id == Conversation.ndr_event_id)
                    .join(RescueCase, RescueCase.ndr_event_id == NDREvent.id)
                    .where(
                        Conversation.tenant_id == self._tenant_id,
                        Conversation.stage.in_((*flow.WAITING, "writing")),
                        RescueCase.status.in_(("resolved", "operations")),
                    )
                )
            )
        for conversation_id, awb, status, resolution, prepaid in finished:
            link = None
            if prepaid:  # also when the booking after it failed: the courier takes no cash any more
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
            case = await session.scalar(select(RescueCase).where(RescueCase.ndr_event_id == ndr.id))
            case_status = case.status if case else None
            opted_out = await service.is_opted_out(session, self._tenant_id, ndr.phone)
            rules = await load_rules(session, self._tenant_id, ndr.brand)
        if not waiting:
            return False

        state = State(chat.stage, dict(chat.draft), chat.misses)
        if state.stage == "done" and case and case.resolution:
            state.draft = dict(case.resolution)  # the choice may come from a person instead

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

        if state.stage == "team":
            async with self._sessions.begin() as session:
                if await resume_after_silence(session, self._tenant_id, ndr.ndr_id):
                    return True  # look at the message again, now that the assistant has the chat

        if (
            opted_out
            or chat.owner is not None
            or (case_status == "operations" and state.stage != "confirm_stop")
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
        if said and said.language and said.language not in rules.languages:
            said = replace(said, language=None)  # so the languages of the brand are offered
        chosen = said.language if said else None
        if chosen or chat.language_chosen:
            language = chosen or chat.language
        language = rules.language(language, chat.language)
        if case_status in ("writing", "resolved") and state.stage in flow.WAITING:
            state.stage = "writing"  # someone recorded a choice on the case meanwhile
        turn = flow.respond(state, said, self._now(), rules) if said else _use_buttons(state)
        # The AI does not know which actions a brand leaves out, and could offer one.
        may_write = not rules.restricted
        turn = await self._write_freely(chat, ndr, turn, state, batch, language, may_write)

        asked_to_stop = state.stage == "confirm_stop" and turn.effect == "opt_out"
        if (turn.effect == "submit" or asked_to_stop) and not in_time:
            turn = Turn(state)  # they had not seen our question yet, so it still needs a yes

        if (
            turn.state.stage in ("confirm", "pincode")
            and turn.state.draft["type"] == "correct_address"
            and "pincode" in turn.state.draft
        ):
            turn = await self._check_pincode(turn)
        if any(key == "fact_served" for key, _ in turn.replies):
            turn = await self._say_if_served(ndr, turn)
        if any(key == "pay_here" for key, _ in turn.replies):
            turn = await self._add_link(ndr, turn)
        return await self._apply(
            chat, ndr, batch, turn, language, said.intent if said else None, language_chosen=bool(chosen)
        )

    async def _understand(
        self, chat: Conversation, ndr: NDREvent, state: State, batch: list[Message]
    ) -> tuple[Said | None, str]:
        """What the messages mean. None when only the AI could tell and it is not available."""
        if batch[0].action is not None:
            return _from_action(batch[0].action), chat.language
        text = "\n".join(message.body for message in batch)
        language = flow.language_of(text, chat.language)

        if state.stage in ("confirm", "confirm_stop") and (answer := flow.yes_or_no(text)):
            return Said(answer), language
        if flow.asks_language(text):
            return Said(Intent.LANGUAGE, language=flow.named_language(text)), language
        about = await self._about_address(chat, ndr, state, text)
        parts = read_address(text)
        in_form = state.stage in ("address", "pincode")
        if in_form:
            safe = hide(text, known_address=ndr.address_line1, customer_name=ndr.customer_name)
        else:
            safe = make_safe(text, known_address=ndr.address_line1, customer_name=ndr.customer_name)
        about_address = in_form or may_hold_address(text, ndr.address_line1)
        by_rules = about or (_address_by_rules(state, text, parts) if about_address else None)
        if self._ai is None or (about_address and not says_something(safe)):
            return by_rules, language

        async with self._sessions() as session:
            calls = await session.scalar(
                select(func.count())
                .select_from(LLMCall)
                .where(LLMCall.conversation_id == chat.id, LLMCall.model == MODEL)
            )
        if (calls or 0) >= MAX_AI_CALLS:
            return Said(Intent.HUMAN), language
        reading, usage = await self._ai.read(safe, ASKED.get(state.stage, ASKED["asking"]))
        await self._record(chat.id, usage)
        if reading is None:
            return by_rules, language
        language = flow.language_from_ai(text, language, reading.language)
        if reading.intent is Intent.LANGUAGE:
            return Said(Intent.LANGUAGE, certain=False, language=flow.named_language(text)), language
        said = flow.from_reading(reading, self._now(), text)
        if (
            state.stage == "confirm"
            and said.day is None
            and said.slot is None
            and flow.agrees(text, said.intent, state.draft["type"])
        ):
            return Said(Intent.YES), language
        if about:
            return _with_address(said, about), language
        if by_rules and _is_correction(said, by_rules, in_form):
            said = replace(said, intent=Intent.FIX_ADDRESS, address=by_rules.address)
        return said, language

    async def _about_address(self, chat: Conversation, ndr: NDREvent, state: State, text: str) -> Said | None:
        """A question about the pincode, a new pincode, or the wish to keep the address we have."""
        if addresses.asks_if_served(text):
            return Said(
                Intent.QUESTION, asks=("served",), pincode=addresses.last_pincode(text), certain=False
            )
        fixing = state.stage in ("address", "pincode") or (
            state.stage == "confirm" and state.draft.get("type") == "correct_address"
        )
        full_form = state.stage == "address" or (fixing and not state.draft.get("same_address"))
        only_pincode = addresses.leaves_house_alone if full_form else addresses.changes_only_pincode
        if only_pincode(text):
            address = {}
            pincode = addresses.last_pincode(text)
            if pincode is None and addresses.refers_back(text):
                pincode = await self._earlier_pincode(chat.id)
            if pincode:
                address["pincode"] = pincode
            if re.search(r"\d", ndr.address_line1):
                address["line1"] = ndr.address_line1
                if landmark := read_address(text).get("landmark"):
                    address["landmark"] = landmark
                return Said(Intent.FIX_ADDRESS, address=address, same_address=True, certain=False)
            return Said(Intent.FIX_ADDRESS, address=address, certain=False)  # ours has no house number
        if addresses.just_the_current_one(text) if fixing else addresses.keeps_address(text):
            return Said(Intent.CHOOSE_SLOT, keeps_address=True, certain=False)
        if state.stage == "pincode" and "pincode" in state.draft and addresses.has_no_landmark(text):
            return Said(Intent.NO, skips=True)
        return None

    async def _earlier_pincode(self, conversation_id: int) -> str | None:
        """The last one the customer wrote, for "use this pincode"."""
        async with self._sessions() as session:
            bodies = await session.scalars(
                select(Message.body)
                .where(Message.conversation_id == conversation_id, Message.sender == "customer")
                .order_by(Message.id.desc())
                .limit(20)
            )
            return next((found for body in bodies if (found := addresses.last_pincode(body))), None)

    async def _write_freely(
        self,
        chat: Conversation,
        ndr: NDREvent,
        turn: Turn,
        state: State,
        batch: list[Message],
        language: str,
        may_write: bool,
    ) -> Turn:
        """Let the AI word a reply to talk, or use the fixed sentence when it breaks a guideline."""
        replies = []
        for key, values in turn.replies:
            if key == "free":
                text = None
                if may_write:
                    text = await self._suggest(chat, ndr, state, batch, language, clear=values["clear"])
                replies.append(("free", {"text": text}) if text else (values["instead"], {}))
            else:
                replies.append((key, values))
        return replace(turn, replies=replies)

    async def _suggest(
        self,
        chat: Conversation,
        ndr: NDREvent,
        state: State,
        batch: list[Message],
        language: str,
        *,
        clear: bool,
    ) -> str | None:
        if self._ai is None:
            return None
        async with self._sessions() as session:
            before = list(
                await session.scalars(
                    select(Message)
                    .where(
                        Message.conversation_id == chat.id,
                        Message.id < batch[0].id,
                        Message.sender != "operator",
                    )
                    .order_by(Message.id.desc())
                    .limit(6)
                )
            )

        def hidden(text: str) -> SafeText:
            return hide(
                text,
                known_address=ndr.address_line1,
                customer_name=ndr.customer_name,
                also_fine=f"{ndr.brand} dellivery",
            )

        earlier = "\n".join(
            f"{'Customer' if message.sender == 'customer' else 'We'}: {hidden(message.body)}"
            for message in reversed(before)
        )
        reply, usage = await self._ai.write(
            hidden("\n".join(message.body for message in batch)),
            asked=ASKED.get(state.stage, ASKED["asking"]),
            earlier=SafeText(earlier),
            brand=ndr.brand,
            language=language,
            clear=clear,
            lead_back=state.stage not in ("confirm", "writing", "done"),
        )
        await self._record(chat.id, usage)
        if reply is None:
            return None
        reply = " ".join(reply.split())
        if problem := guard.problem(reply, language):
            log.info("Suggested reply dropped: %s", problem)
            return None
        breaks, usage = await self._ai.breaks_rules(reply)
        await self._record(chat.id, usage)
        if breaks:
            log.info("Suggested reply dropped: the second check said no")
            return None
        return reply

    async def _check_pincode(self, turn: Turn) -> Turn:
        """Before the customer confirms an address, not after."""
        draft = turn.state.draft
        if draft.get("checked_pincode") == draft["pincode"]:
            return turn
        try:
            await service.check_pincode(self._tms, draft["pincode"])
        except service.NotAllowed:
            del draft["pincode"]
            draft.pop("landmark_asked", None)
            return Turn(State(_address_stage(draft), draft), [("bad_pincode", {})])
        draft["checked_pincode"] = draft["pincode"]
        return turn

    async def _say_if_served(self, ndr: NDREvent, turn: Turn) -> Turn:
        """Ask the TMS about the pincode in the question, or about the one we have."""
        replies = []
        for key, values in turn.replies:
            if key == "fact_served":
                pincode = values["pincode"] or ndr.pincode
                try:
                    await service.check_pincode(self._tms, pincode)
                except service.NotAllowed:
                    key = "fact_not_served"
                values = {"pincode": pincode}
            replies.append((key, values))
        return replace(turn, replies=replies)

    async def _add_link(self, ndr: NDREvent, turn: Turn) -> Turn:
        """Ask the TMS for the link. When it no longer waits for the payment, a person looks at it."""
        shipment = await self._tms.get_shipment(ndr.awb)
        if shipment.payment_mode != "PREPAID_PENDING" or not shipment.payment_link:
            return Turn(
                State("team", turn.state.draft), [("handed_over", {})], "hand_over", "payment_problem"
            )
        link = {"link": shipment.payment_link}
        replies = [(key, link if key == "pay_here" else values) for key, values in turn.replies]
        return replace(turn, replies=replies)

    async def _submit(self, chat: Conversation, ndr: NDREvent, draft: dict[str, Any]) -> None:
        wanted = {key: value for key, value in draft.items() if key not in NOTES}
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
        *,
        language_chosen: bool = False,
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
            stored.language_chosen |= language_chosen
            await session.execute(
                update(Message)
                .where(Message.id.in_([m.id for m in handled]))
                .values(handled=True, intent=intent)
            )
            if may_speak:
                rules = await load_rules(session, self._tenant_id, ndr.brand)
                for key, values in turn.replies:
                    text = _render(key, values, turn.state, ndr, language, now, rules)
                    _say(session, chat.id, text, now)
        return True

    async def _wait_for_tms(self, conversation_id: int) -> None:
        """Leave the message waiting, and tell the customer once that it takes longer."""
        async with self._sessions.begin() as session:
            chat, ndr = await _lock(session, conversation_id)
            if chat.owner is not None:
                return  # taken over meanwhile, so nothing waits for the TMS any more
            if chat.retry_at is None and await self._may_speak(session, chat, ndr):
                _say(session, chat.id, wording.say("one_moment", chat.language), self._now())
            chat.retry_at = self._now() + self._tms_retry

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
                    "skip": Intent.NO,
                    "keep_address": Intent.CHOOSE_SLOT,
                }[action["value"]],
                skips=action["value"] == "skip",
                keeps_address=action["value"] == "keep_address",
            )
        case "slot":
            return Said(Intent.CHOOSE_SLOT, date.fromisoformat(action["date"]), Slot(action["slot"]))
    return Said(Intent.FIX_ADDRESS, address={part: action[part] for part in flow.ADDRESS_PARTS})


def _address_by_rules(state: State, text: str, parts: dict[str, str]) -> Said:
    """What a message about the address means without the AI."""
    asked_landmark = state.stage == "pincode" and "pincode" in state.draft
    if asked_landmark and "pincode" not in parts and not gives_address(parts):
        landmark = parts.get("landmark", text.replace("\n", " "))
        return Said(Intent.FIX_ADDRESS, address={"landmark": landmark.strip()})
    if not parts and state.stage in ("address", "pincode"):
        if [part for part in flow.ADDRESS_PARTS if part not in state.draft] != ["landmark"]:
            return Said(Intent.UNCLEAR)
        parts = {"landmark": text.replace("\n", " ").strip()}
    return Said(Intent.FIX_ADDRESS, address=parts)


def _with_address(said: Said, about: Said) -> Said:
    """What the rules found about the address, with the day and the other wishes that the AI found."""
    first = (Intent.STOP, Intent.HUMAN, Intent.ABUSIVE, Intent.DISCOUNT, *flow.RETURN_REASONS)
    if said.intent in first and not (about.skips or about.asks):
        return said
    asks = tuple(topic for topic in said.asks if topic != "other")
    if about.asks:
        intent = said.intent if said.intent in (*first, Intent.PAY_ONLINE) else about.intent
        return replace(said, intent=intent, asks=(*about.asks, *asks), pincode=about.pincode)
    return replace(about, day=said.day, slot=said.slot, asks=() if about.keeps_address else asks)


def _address_stage(draft: dict[str, Any]) -> str:
    return "pincode" if draft.get("same_address") else "address"


def _is_correction(said: Said, by_rules: Said, in_form: bool) -> bool:
    """Whether the address parts found by the rules count, now that the AI has read the rest."""
    if said.intent in (Intent.STOP, Intent.HUMAN, Intent.ABUSIVE, Intent.DISCOUNT, *flow.RETURN_REASONS):
        return False
    if by_rules.intent is not Intent.FIX_ADDRESS:
        return False
    if said.intent is Intent.FIX_ADDRESS or gives_address(by_rules.address):
        return True
    # In the form almost anything can be a part of an address, but not a question.
    return (
        in_form and said.intent in (Intent.UNCLEAR, Intent.YES, Intent.OFF_TOPIC) and bool(by_rules.address)
    )


def _use_buttons(state: State) -> Turn:
    """The AI is unavailable. That is not the customer's fault, so it does not count as a miss."""
    return Turn(state, [("already_done" if state.stage in ("writing", "done") else "ask_again", {})])


def _not_allowed(state: State, code: str, now: datetime) -> Turn:
    """The choice was refused at the last moment."""
    if code in ("slot_passed", "date_in_past"):
        return flow.advance(dict(state.draft), now)
    if code.startswith("pincode"):
        draft = {key: value for key, value in state.draft.items() if key not in ("pincode", "landmark_asked")}
        return Turn(State(_address_stage(draft), draft), [("bad_pincode", {})])
    return Turn(State("team", state.draft), [("handed_over", {})], "hand_over", code)


def _render(
    key: str,
    values: dict[str, Any],
    state: State,
    ndr: NDREvent,
    language: str,
    now: datetime,
    rules: Brand,
) -> str:
    if key == "free":
        return str(values["text"])
    draft = state.draft
    texts = {"brand": ndr.brand, **wording.brand_words(rules, language)}
    if "link" in values:
        texts["link"] = values["link"]
    if "day" in values:
        texts["day"] = wording.day_name(values["day"], language)
    if "missing" in values:
        texts["missing"] = ", ".join(wording.label(part, language) for part in values["missing"])
    if "date" in draft and "slot" in draft:
        texts["when"] = wording.when(date.fromisoformat(draft["date"]), draft["slot"], language)
    if "line1" in draft and "pincode" in draft:
        parts = (draft["line1"], draft.get("landmark"), ndr.city, draft["pincode"])
        texts["address"] = ", ".join(part for part in parts if part)
    if "pincode" in values:
        texts["pincode"] = values["pincode"]
    match key:
        case "fact_current_address":
            settled = state.stage in ("writing", "done")
            old = f"{ndr.address_line1}, {ndr.city}, {ndr.pincode}"
            texts["current"] = texts.get("address", old) if settled else old
        case "fact_order_details":
            items = ", ".join(f"{item['qty']} × {item['name']}" for item in ndr.items)
            if not items:
                key = "dont_know"
            texts["items"] = items
        case "fact_amount_to_pay" | "fact_how_to_pay" if ndr.payment_mode != "COD":
            key = "dont_know"
        case "fact_amount_to_pay":
            texts["amount"] = f"{ndr.cod_amount:,.2f}".removesuffix(".00")
        case "fact_delivery_status" if state.stage == "writing":
            key = "sending"
        case "fact_delivery_status" if state.stage == "done":
            returned = draft.get("type") == "return_to_origin"
            key = "returned" if returned else "booked" if "when" in texts else "already_done"
        case "fact_delivery_status":
            texts["tried"] = wording.day_name(ndr.attempted_at.astimezone(IST).date(), language)
            texts["reason"] = wording.reason(ndr.reason_code, language)
        case "fact_possible_days":
            texts["days"] = "; ".join(wording.day_name(day, language) for day, _ in available_slots(now))
    return wording.say(wording.for_brand(key, rules), language, **texts)


def _outcome(status: str, resolution: dict[str, Any] | None, link: str | None, language: str) -> list[str]:
    pay = [wording.say("pay_here", language, link=link)] if link else []
    if status == "operations" or resolution is None:
        return [*pay, wording.say("handed_over", language)]
    if resolution["type"] == "return_to_origin":
        return [wording.say("returned", language)]
    slot = wording.when(date.fromisoformat(resolution["date"]), resolution["slot"], language)
    return [wording.say("booked", language, when=slot), *pay]
