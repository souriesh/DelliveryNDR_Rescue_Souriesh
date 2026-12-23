"""The customer chat, with the real Sarvam client talking to a fake AI."""

import asyncio
import json
import logging
import string
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import update

from api.cases import service
from api.cases.models import AuditEvent
from api.cases.rules import IST
from api.conversations import wording
from api.conversations.agent import Agent, CannotOpen, open_conversation
from api.conversations.flow import from_reading, is_stop, language_from_ai, language_of, yes_or_no
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.privacy import make_safe, may_hold_address, read_address
from api.conversations.routes import router
from api.ndrs.models import NDREvent
from integrations.ai.sarvam import SCHEMA, Intent, Reading, SarvamClient
from tests.database import with_database
from tests.test_cases import NOW, PHONE, World

NONE = {"intent": "unclear", "day": "none", "day_of_month": 0, "slot": "none", "language": "en"}
SECRETS = (PHONE, "Asha", "Secret", "Shanti", "Flat 302", "SBI ATM", "400021")


class FakeAI:
    """Answers with the reading registered for a word in the message."""

    def __init__(self):
        self.knows = {
            "tomorrow evening": {"intent": "choose_slot", "day": "tomorrow", "slot": "evening"},
            "come sunday": {"intent": "choose_slot", "day": "sunday"},
            "come friday": {"intent": "choose_slot", "day": "friday"},
            "in the morning": {"intent": "choose_slot", "slot": "morning"},
            "redeliver": {"intent": "choose_slot"},
            "upi": {"intent": "pay_online"},
            "never ordered": {"intent": "did_not_order"},
            "don't want": {"intent": "no_longer_wants"},
            "discount": {"intent": "discount_or_refund"},
            "cricket": {"intent": "off_topic"},
            "idiots": {"intent": "abusive"},
            "manager": {"intent": "wants_human"},
            "leave me alone": {"intent": "stop_messages"},
            "chahiye": {
                "intent": "choose_slot",
                "day": "tomorrow",
                "slot": "morning",
                "language": "hinglish",
            },
        }
        self.requests = []
        self.status = 200
        self.before_answer = None

    async def __call__(self, request):
        self.requests.append(request.content.decode())
        if self.before_answer:
            await self.before_answer()
        if self.status != 200:
            return httpx.Response(self.status, json={})
        said = json.loads(request.content)["messages"][-1]["content"].lower()
        found = next((reading for words, reading in self.knows.items() if words in said), {})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(NONE | found)}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 40},
            },
        )


class Chat(World):
    def __init__(self, sessions, ai=True):
        super().__init__(sessions)
        self.ai = FakeAI()
        self.sarvam = (
            SarvamClient(SecretStr("ai-key"), transport=httpx.MockTransport(self.ai)) if ai else None
        )
        self.agent = self.new_agent()

    def new_agent(self):
        return Agent(self.tms, self.sessions, "t1", self.writer, self.sarvam, now=lambda: self.now)

    async def open(self, ndr_id="NDR1"):
        async with self.sessions.begin() as session:
            [ndr] = [ndr for ndr in await self.rows(NDREvent) if ndr.ndr_id == ndr_id]
            return await open_conversation(session, ndr, self.now)

    async def put(self, *messages, chat_id=1):
        """Save customer messages without answering them. A dict is a button or form."""
        async with self.sessions.begin() as session:
            for message in messages:
                pressed = isinstance(message, dict)
                session.add(
                    Message(
                        conversation_id=chat_id,
                        sender="customer",
                        body="pressed" if pressed else message,
                        action=message if pressed else None,
                        handled=False,
                        at=self.now,
                    )
                )
            await session.execute(
                update(Conversation).where(Conversation.id == chat_id).values(last_activity_at=self.now)
            )

    async def say(self, *messages):
        """Send messages one by one, let everything run, and return the new replies."""
        before = len(await self.bot())
        for message in messages:
            await self.put(message)
            await self.settle()
        return (await self.bot())[before:]

    async def settle(self):
        await self.agent.answer_due()
        await self.writer.run_due()
        await self.agent.report_outcomes()

    async def bot(self):
        return [message.body for message in await self.rows(Message) if message.sender == "bot"]

    async def chat(self):
        return (await self.rows(Conversation))[0]


def chatting(body, **options):
    async def run(sessions):
        world = Chat(sessions, **options)
        await world.store()
        await world.open()
        await body(world)

    with_database(run)


def press(value):
    return {"type": "choice", "value": value}


FORM = {"type": "address", "line1": "Flat 302, Shanti Apartments", "landmark": "SBI ATM", "pincode": "400021"}
ADDRESS_TEXT = "The address is wrong. It is Flat 302, Shanti Apartments, near SBI ATM, pincode 400021"


# Whole conversations


def test_reschedule_is_confirmed_only_after_the_tms():
    async def body(world):
        assert await world.say("Please come tomorrow evening") == [
            "Deliver on Thursday, 24 December, evening. Is that correct?"
        ]
        assert world.fake.applied == []
        await world.put("Yes, correct")
        await world.agent.answer_due()
        await world.agent.report_outcomes()  # too early: the TMS has not answered
        assert (await world.bot())[-1].startswith("Thank you. We are sending")
        await world.writer.run_due()
        await world.agent.report_outcomes()
        assert (await world.bot())[
            -1
        ] == "Confirmed. We will try to deliver on Thursday, 24 December, evening."
        assert world.fake.applied[0][1]["slot"] == "evening"
        assert (await world.chat()).stage == "done"

    chatting(body)


def test_address_is_corrected_without_the_ai():
    async def body(world):
        [question] = await world.say(ADDRESS_TEXT)
        assert "Flat 302, Shanti Apartments, SBI ATM, 400021" in question
        assert "Thursday, 24 December, morning" in question  # proposed, because they gave no time
        await world.say("Yes, correct")
        assert world.fake.actions() == ["address", "reattempt"]
        assert world.fake.applied[0][1]["line1"] == "Flat 302, Shanti Apartments"
        assert world.ai.requests == []

    chatting(body)


def test_address_can_be_given_in_pieces():
    async def body(world):
        assert "house number and street, landmark, pincode" in (await world.say("my address is wrong"))[0]
        assert "landmark, pincode" in (await world.say("Flat 302, Shanti Apartments"))[0]
        assert (await world.say("landmark SBI ATM"))[0].endswith("pincode.")
        assert (await world.say("40002"))[0].startswith("We cannot deliver to that pincode")
        assert "Is that correct?" in (await world.say("Sorry, it is 400021"))[0]
        assert world.ai.requests == []

    chatting(body)


def test_unserviceable_pincode_is_caught_before_the_customer_confirms():
    async def body(world):
        [reply] = await world.say(ADDRESS_TEXT.replace("400021", "110001"))
        assert reply.startswith("We cannot deliver to that pincode")
        assert "400021" in (await world.say("400021"))[0]

    chatting(body)


def test_pay_online_sends_the_link_after_booking():
    async def body(world):
        assert "pay online" in (await world.say("Can I pay by UPI?"))[0].lower()
        replies = await world.say("yes")
        assert world.fake.actions() == ["payment-mode", "reattempt"]
        assert replies[-1].endswith("https://pay.test/SECRET")

    chatting(body)


@pytest.mark.parametrize("words", ["I never ordered this", "I don't want it"])
@pytest.mark.parametrize("second", ["yes", "again"])
def test_return_needs_one_confirmation(words, second):
    async def body(world):
        [question] = await world.say(words)
        assert "cannot be undone" in question and world.fake.applied == []
        assert ("family member" in question) == ("never" in words)
        replies = await world.say(words if second == "again" else second)
        assert world.fake.actions() == ["rto"] and "going back to the seller" in replies[-1]

    chatting(body)


def test_saying_no_to_the_return_keeps_the_parcel():
    async def body(world):
        await world.say("I don't want it")
        assert (await world.say("No"))[0].startswith("No problem")
        await world.say("tomorrow evening", "yes")
        assert world.fake.actions() == ["reattempt"]

    chatting(body)


def test_choices_are_filled_in_step_by_step():
    async def body(world):
        assert (await world.say("please redeliver"))[0].startswith("Which day")
        assert (await world.say("come friday"))[0] == "What time on Friday, 25 December?"
        assert "Friday, 25 December, morning" in (await world.say("in the morning"))[0]
        assert "Thursday, 24 December, evening" in (await world.say("no, tomorrow evening"))[0]

    chatting(body)


def test_impossible_days_are_refused():
    async def body(world):
        assert "3 days ahead" in (await world.say("come sunday"))[0]  # 4 days ahead of Wednesday
        world.now += timedelta(days=1)
        assert "Sundays" in (await world.say("come sunday"))[0]
        assert world.fake.applied == []

    chatting(body)


def test_everything_works_with_buttons_and_no_ai():
    async def body(world):
        assert (await world.say("Please come tomorrow evening"))[0].startswith("Sorry, we did not")
        assert (await world.chat()).misses == 0  # not the customer's fault
        await world.say(press("reschedule"))
        assert (await world.chat()).stage == "slot"
        await world.say({"type": "slot", "date": "2026-12-24", "slot": "morning"}, press("yes"))
        assert world.fake.actions() == ["reattempt"]

    chatting(body, ai=False)


@pytest.mark.parametrize("status", [402, 403, 429, 500])
def test_ai_failure_falls_back_to_buttons(status, monkeypatch):
    async def body(world):
        world.ai.status = status
        assert (await world.say("Please come tomorrow evening"))[0].startswith("Sorry, we did not")
        await world.say(press("correct_address"), FORM, press("yes"))
        assert world.fake.actions() == ["address", "reattempt"]
        [call] = await world.rows(LLMCall)
        assert not call.ok

    monkeypatch.setattr("integrations.ai.sarvam.asyncio.sleep", _no_sleep)
    chatting(body)


async def _no_sleep(_):
    pass


def test_replies_follow_the_customers_language():
    async def body(world):
        assert "Kya yeh sahi hai?" in (await world.say("Haan chahiye"))[0]
        assert "क्या यह सही है?" in (await world.say("tomorrow evening नमस्ते"))[0]
        assert "இது சரியா?" in (await world.say("tomorrow evening வணக்கம்"))[0]
        assert "உறுதி" in (await world.say("ஆம், சரி"))[-1]

    chatting(body)


@pytest.mark.parametrize(
    ("text", "by_ai", "language"),
    [
        ("thoda discount do toh le lunga", "hi", "hinglish"),
        ("naalaikku evening vaanga", "ta", "ta"),
        ("tomorrow evening", "en", "en"),
        ("कल UPI से", "hinglish", "hi"),
    ],
)
def test_language_combines_the_script_and_the_ai(text, by_ai, language):
    assert language_from_ai(text, language_of(text, "en"), by_ai) == language


# Rules


def test_discount_is_never_promised():
    async def body(world):
        [reply] = await world.say("Give me a discount and I will take it")
        assert reply.startswith("We cannot offer refunds, discounts or free delivery")

    chatting(body)


def test_only_the_refusal_mentions_money_off():
    for key, texts in wording.TEXT.items():
        if key != "no_promise":
            for word in ("refund", "discount", "free", "छूट", "मुफ़्त", "रिफंड", "தள்ளுபடி", "இலவச"):
                assert not any(word in text.lower() for text in texts.values()), (key, word)


def test_every_sentence_exists_in_every_language_with_the_same_gaps():
    def gaps(text):
        return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)

    for key, texts in (wording.TEXT | wording.LABELS).items():
        assert set(texts) == set(wording.LANGUAGES), key
        assert len({tuple(gaps(text)) for text in texts.values()}) == 1, key


def test_abuse_ends_politely_and_operations_can_see_it():
    async def body(world):
        assert (await world.say("You idiots"))[0].startswith("We are sorry for the trouble")
        assert (await world.case()).handoff_reason == "abusive"
        assert await world.say("idiots", "hello?") == []  # the bot stays silent
        assert world.fake.calls == []

    chatting(body)


def test_off_topic_is_steered_back_then_handed_over():
    async def body(world):
        assert "only help with your Plum delivery" in (await world.say("cricket score?"))[0]
        await world.say("cricket")
        assert (await world.say("cricket"))[0].startswith("We have passed this to our team")
        assert (await world.case()).handoff_reason == "not_understood"

    chatting(body)


def test_asking_for_a_person_hands_over():
    async def body(world):
        await world.say("let me talk to the manager")
        assert (await world.case()).handoff_reason == "asked_for_person"

    chatting(body)


def test_change_after_booking_goes_to_operations():
    async def body(world):
        await world.say("tomorrow evening", "yes")
        assert (await world.say("ok thanks"))[0].startswith("Your request is already recorded")
        await world.say("come friday")
        assert (await world.case()).handoff_reason == "change_requested"
        assert world.fake.actions() == ["reattempt"]

    chatting(body)


def test_address_and_online_payment_together_go_to_operations():
    async def body(world):
        await world.say(ADDRESS_TEXT, "and send UPI link")
        assert (await world.case()).handoff_reason == "address_and_payment"

    chatting(body)


# STOP


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "stop.",
        "Please stop",
        "Stop messaging me",
        "stop bhejna band karo",
        "UNSUBSCRIBE",
        "don't message me again",
        "message mat bhejo",
        "मैसेज भेजना बंद करो",
        "செய்தி அனுப்ப வேண்டாம்",
    ],
)
def test_stop_is_recognised_without_the_ai(text):
    assert is_stop(text)


@pytest.mark.parametrize(
    "text",
    [
        "near the bus stop",
        "Bus Stop, 400021",
        "nonstop calls yesterday",
        "Pagal ho kya, baar baar message kyun",
        "Tum log bekaar ho, dimaag mat khao",
        "yes",
    ],
)
def test_other_messages_are_not_stop(text):
    assert not is_stop(text)


def test_stop_is_confirmed_once_and_then_silence():
    async def body(world):
        assert await world.say("STOP") == ["Done. We will not message you again."]
        assert world.fake.actions() == ["opt-out"]
        assert await world.say("STOP", "hello", press("reschedule")) == []
        world.now += timedelta(hours=3)
        await world.agent.follow_up()
        assert len(await world.bot()) == 2  # the opening and the confirmation
        assert world.ai.requests == []

    chatting(body)


def test_stop_also_silences_other_chats_with_the_same_phone():
    async def body(world):
        await world.store("NDR2", awb="DLV2", attempted_at="2026-12-23T03:00:00Z")
        await world.open("NDR2")
        await world.say("STOP")
        before = len(await world.bot())
        await world.put("tomorrow evening", chat_id=2)
        await world.settle()
        world.now += timedelta(hours=1)
        await world.agent.follow_up()
        await world.store("NDR3", awb="DLV3", attempted_at="2026-12-23T03:30:00Z")
        await world.agent.open_new()
        assert len(await world.bot()) == before
        with pytest.raises(CannotOpen, match="opted_out"):
            await world.open("NDR3")

    chatting(body)


def test_stop_while_the_ai_is_thinking_wins():
    async def body(world):
        async def stop():
            world.ai.before_answer = None
            await world.put("STOP")

        world.ai.before_answer = stop
        assert await world.say("tomorrow evening") == ["Done. We will not message you again."]

    chatting(body)


@pytest.mark.parametrize("tms_down", [False, True])
def test_yes_then_stop_saves_the_choice_first(tms_down):
    async def body(world):
        await world.say(ADDRESS_TEXT)
        if tms_down:
            world.fake.faults["400021"] = ["500"] * 5
        await world.put("yes", "STOP")
        before = len(await world.bot())
        await world.settle()
        assert (await world.bot())[before:] == ["Done. We will not message you again."]
        assert world.fake.actions() == (["opt-out"] if tms_down else ["address", "reattempt", "opt-out"])
        if tms_down:
            assert (await world.case()).status == "operations"

    chatting(body)


# Timing


def test_one_reminder_then_operations():
    async def body(world):
        opened = world.now
        for minutes, messages, stage in [
            (44, 1, "asking"),
            (45, 2, "asking"),
            (60, 2, "asking"),
            (89, 2, "asking"),
            (90, 2, "team"),
            (300, 2, "team"),
        ]:
            world.now = opened + timedelta(minutes=minutes)
            await world.agent.follow_up()
            assert (len(await world.bot()), (await world.chat()).stage) == (messages, stage), minutes
        assert (await world.case()).handoff_reason == "no_reply"

    chatting(body)


def test_reply_restarts_the_clock_but_not_the_reminder():
    async def body(world):
        world.now += timedelta(minutes=50)
        await world.agent.follow_up()
        await world.say("please redeliver")
        world.now += timedelta(minutes=60)
        await world.agent.follow_up()
        assert (await world.chat()).stage == "slot"
        world.now += timedelta(minutes=31)
        await world.agent.follow_up()
        assert (await world.chat()).stage == "team"
        assert sum("reminder" in text for text in await world.bot()) == 1

    chatting(body)


def test_after_an_outage_the_reminder_still_gets_time():
    async def body(world):
        world.now += timedelta(hours=5)
        await world.agent.follow_up()
        await world.agent.follow_up()
        assert (await world.chat()).stage == "asking" and len(await world.bot()) == 2
        world.now += timedelta(minutes=45)
        await world.agent.follow_up()
        assert (await world.chat()).stage == "team"

    chatting(body)


def test_silence_does_not_override_a_choice_made_by_staff():
    async def body(world):
        from tests.test_cases import RESCHEDULE

        world.fake.faults["reattempt"] = ["500"] * 5
        await world.choose(RESCHEDULE)
        await world.writer.run_due()
        world.now += timedelta(hours=1)
        await world.agent.follow_up()
        world.now += timedelta(hours=1)
        await world.agent.follow_up()
        assert (await world.case()).status == "writing"
        await world.settle()
        assert (await world.bot())[-1].startswith("Confirmed")

    chatting(body)


def test_only_fresh_and_current_ndrs_are_contacted():
    async def run(sessions):
        world = Chat(sessions)  # it is 03:30 UTC
        await world.store("OLD", awb="A", attempted_at="2026-12-22T21:00:00Z")
        await world.store("NEW", awb="B", attempted_at="2026-12-23T03:00:00Z")
        await world.store("FIRST", awb="C", attempted_at="2026-12-23T01:00:00Z")
        await world.store("SECOND", awb="C", attempted_at="2026-12-23T02:00:00Z")
        await world.agent.open_new()
        await world.agent.open_new()
        ndrs = {ndr.id: ndr.ndr_id for ndr in await world.rows(NDREvent)}
        assert {ndrs[chat.ndr_event_id] for chat in await world.rows(Conversation)} == {"NEW", "SECOND"}
        assert len(await world.bot()) == 2

    with_database(run)


# Failures and races


def test_double_click_does_not_confirm_a_return():
    async def body(world):
        await world.put(press("no_longer_wants"), press("no_longer_wants"))
        await world.settle()
        assert (await world.chat()).stage == "confirm" and world.fake.applied == []
        assert len(await world.bot()) == 2  # asked once, not twice
        await world.say(press("yes"))
        assert world.fake.actions() == ["rto"]

    chatting(body)


def test_double_click_is_answered_once():
    async def body(world):
        await world.put(press("reschedule"), press("reschedule"))
        await world.settle()
        assert len(await world.bot()) == 2

    chatting(body)


def test_quick_repeated_text_does_not_confirm_a_return():
    async def body(world):
        async def repeat():
            world.ai.before_answer = None
            await world.put("I don't want it")

        world.ai.before_answer = repeat
        await world.say("I don't want it")
        assert (await world.chat()).stage == "confirm" and world.fake.applied == []

    chatting(body)


def test_rapid_messages_are_read_together():
    async def body(world):
        await world.put("hi", "please", "come tomorrow evening")
        await world.settle()
        assert len(world.ai.requests) == 1 and len(await world.bot()) == 2

    chatting(body)


def test_tms_outage_pauses_the_chat_and_resumes_by_itself():
    async def body(world):
        world.fake.faults["400021"] = ["500"] * 10
        assert "slow right now" in (await world.say(ADDRESS_TEXT))[0]
        await world.settle()  # not due yet
        for _ in range(2):
            world.now += timedelta(seconds=31)
            await world.settle()
        texts = await world.bot()
        assert sum("slow right now" in text for text in texts) == 1
        assert "Is that correct?" in texts[-1]

    chatting(body)


def test_yes_during_an_outage_still_counts():
    async def body(world):
        await world.say(ADDRESS_TEXT)
        world.fake.faults["400021"] = ["500"] * 5
        await world.say("yes")
        assert world.fake.applied == []
        world.now += timedelta(seconds=31)
        await world.settle()
        assert world.fake.actions() == ["address", "reattempt"]

    chatting(body)


def test_slot_that_passed_before_the_yes_is_asked_again():
    async def body(world):
        await world.say(press("reschedule"), {"type": "slot", "date": "2026-12-23", "slot": "morning"})
        world.now += timedelta(hours=4)
        assert "already passed" in (await world.say("yes"))[0]
        assert world.fake.applied == [] and (await world.chat()).stage == "slot"

    chatting(body)


@pytest.mark.parametrize("step", ["choose_resolution", "opt_out"])
def test_crash_after_the_effect_repeats_it_safely(step, monkeypatch):
    async def body(world):
        await world.say("tomorrow evening")
        real = getattr(service, step)

        async def crash(*args, **kwargs):
            await real(*args, **kwargs)
            raise RuntimeError

        monkeypatch.setattr(service, step, crash)
        await world.put("yes" if step == "choose_resolution" else "STOP")
        await world.agent.answer_due()
        monkeypatch.setattr(service, step, real)
        world.agent = world.new_agent()
        await world.settle()
        assert len(world.fake.applied) == 1
        assert (await world.chat()).stage == ("done" if step == "choose_resolution" else "stopped")

    chatting(body)


def test_failed_write_is_not_reported_as_booked():
    async def body(world):
        world.fake.faults["reattempt"] = [422]
        replies = await world.say("tomorrow evening", "yes")
        assert replies[-1].startswith("We have passed this to our team")
        assert not any("Confirmed" in reply for reply in replies)

    chatting(body)


def test_worker_answers_on_its_own():
    async def body(world):
        running = asyncio.create_task(world.agent.run_forever())
        await world.put("tomorrow evening")
        world.agent.nudge()
        for _ in range(100):
            if len(await world.bot()) == 2:
                break
            await asyncio.sleep(0.05)
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        assert len(await world.bot()) == 2

    chatting(body)


# Privacy


def test_no_phone_or_address_reaches_the_ai():
    async def body(world):
        await world.say(
            "Asha here, tomorrow evening, call me on 99999 88888",
            "Flat 302, Shanti Apartments, near SBI ATM, 400021",
            "no",
            "my number is +91-9999988888, redeliver",
            "it is on Secret Street",
            press("no"),
            "९९९९९८८८८८ tomorrow evening",
        )
        sent = "\n".join(world.ai.requests)
        assert len(world.ai.requests) >= 3 and "[number]" in sent and "[name]" in sent
        for private in (*SECRETS, "99999", "88888", "९९९", "Plum", "DLV1", "NDR1"):
            assert private not in sent, private

    chatting(body)


@pytest.mark.parametrize(
    "text",
    [
        "B-17, Green Park Extension",
        "House 14, 2nd Cross, Kamaraj Nagar",
        "I moved to Whitefield",
        "SBI ATM ke paas",
        "मकान 14, गली 2",
        "पता गलत है",
        "முகவரி தவறு",
        "560038",
        "५६००३८",
        "560 038",
        "12/4 second line",
        "opposite Hanuman temple",
        "behind the school",
        "it says secret but that is old",
    ],
)
def test_possible_addresses_are_held_back(text):
    assert may_hold_address(text, known_address="1 Secret Street")
    assert make_safe(text, known_address="1 Secret Street", customer_name="") is None


@pytest.mark.parametrize(
    "text",
    [
        "kal shaam 6 baje aao",
        "mujhe pata nahi",
        "Give me 20% discount",
        "26th evening",
        "மதியம் வாருங்கள்",
        "कल दोपहर को",
    ],
)
def test_ordinary_messages_are_not_held_back(text):
    assert make_safe(text, known_address="1 Secret Street", customer_name="Asha") == text


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        (ADDRESS_TEXT, ("Flat 302, Shanti Apartments", "SBI ATM", "400021")),
        (
            "House no is missing. Full address: B-17, Green Park Extension, landmark SBI ATM, 400021",
            ("B-17, Green Park Extension", "SBI ATM", "400021"),
        ),
        (
            "Address galat hai. Plot 9, Lane 4, Hanuman temple ke paas, pincode 40002",
            ("Plot 9, Lane 4", "Hanuman temple", "40002"),
        ),
        (
            "पता गलत है। B-17, Green Park, SBI ATM के पास, पिनकोड ८०००१२",
            ("B-17, Green Park", "SBI ATM", "800012"),
        ),
        (
            "முகவரி தவறு. Plot 9, Lane 4, SBI ATM அருகில், பின்கோடு 641012",
            ("Plot 9, Lane 4", "SBI ATM", "641012"),
        ),
        ("Sorry, 110016 hai", (None, None, "110016")),
        ("call 98765 43210", (None, None, None)),
    ],
)
def test_addresses_are_read_without_the_ai(text, parts):
    found = read_address(text)
    assert (found.get("line1"), found.get("landmark"), found.get("pincode")) == parts


# Understanding


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Yes, correct", Intent.YES),
        ("Haan sahi hai", Intent.YES),
        ("हाँ, सही है", Intent.YES),
        ("ஆம், சரி", Intent.YES),
        ("ji", Intent.YES),
        ("No", Intent.NO),
        ("ji nahi", Intent.NO),
        ("नहीं", Intent.NO),
        ("yes but evening", None),
        ("", None),
        ("👍", None),
    ],
)
def test_plain_yes_and_no(text, answer):
    assert yes_or_no(text) == answer


@pytest.mark.parametrize(
    ("reading", "day"),
    [
        ({"day": "today"}, "2026-12-23"),
        ({"day": "day_after_tomorrow"}, "2026-12-25"),
        ({"day": "saturday"}, "2026-12-26"),
        ({"day": "wednesday"}, "2026-12-23"),
        ({"day_of_month": 25}, "2026-12-25"),
        ({"day_of_month": 2}, "2027-01-02"),
        ({}, None),
    ],
)
def test_days_become_dates_in_india_time(reading, day):
    just_after_midnight = datetime(2026, 12, 23, 0, 5, tzinfo=IST).astimezone(UTC)
    said = from_reading(Reading.model_validate(NONE | reading), just_after_midnight)
    assert (said.day.isoformat() if said.day else None) == day


def test_schema_matches_the_reading():
    assert set(SCHEMA["properties"]) == set(Reading.model_fields) == set(SCHEMA["required"])
    for name in ("intent", "day", "slot", "language"):
        for value in SCHEMA["properties"][name]["enum"]:
            Reading.model_validate(NONE | {name: value})


@pytest.mark.parametrize("content", ["not json", "{}", '{"intent": "refund_now"}', None])
def test_unusable_ai_answers_are_discarded(content):
    def answer(_):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": None})

    async def ask():
        client = SarvamClient(SecretStr("k"), transport=httpx.MockTransport(answer))
        return await client.read(make_safe("hello", known_address="", customer_name=""), "x")

    reading, usage = asyncio.run(ask())
    assert reading is None and not usage.ok


def test_cost_is_recorded_without_content():
    async def body(world):
        await world.say("tomorrow evening")
        [call] = await world.rows(LLMCall)
        assert (call.input_tokens, call.output_tokens, float(call.cost_inr)) == (1000, 40, 0.011)

    chatting(body)


# API


def test_api_needs_the_token_and_logs_nothing_private(caplog):
    caplog.set_level(logging.DEBUG)

    async def run(sessions):
        world = Chat(sessions)
        world.now = datetime.now(UTC)
        await world.store()
        app = FastAPI()
        app.include_router(router)
        app.state.sessions, app.state.tenant_id, app.state.agent = world.sessions, "t1", world.agent
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            started = await client.post("/conversations", json={"ndr_id": "NDR1"})
            again = await client.post("/conversations", json={"ndr_id": "NDR1"})
            assert started.status_code == 201 and started.json() == again.json()
            assert (await client.post("/conversations", json={"ndr_id": "X"})).status_code == 404
            token = {"X-Chat-Token": started.json()["token"]}

            assert (await client.get("/chat")).status_code == 422
            assert (await client.get("/chat", headers={"X-Chat-Token": "guess"})).status_code == 404
            view = (await client.get("/chat", headers=token)).json()
            assert view["status"] == "bot" and len(view["choices"]) == 6 and len(view["messages"]) == 1

            async def send(body):
                reply = await client.post("/chat/messages", json=body, headers=token)
                world.now = datetime.now(UTC)
                await world.settle()
                return reply

            assert (await send(press("reschedule"))).json()["thinking"] is True
            view = (await client.get("/chat", headers=token)).json()
            assert view["slots"] and not view["thinking"]
            await send(press("correct_address"))
            assert (await client.get("/chat", headers=token)).json()["address_form"]["labels"]
            await send(FORM)
            view = (await client.get("/chat", headers=token)).json()
            assert [choice["value"] for choice in view["choices"]] == ["yes", "no"]
            for bad in (
                {"type": "text", "text": " "},
                {"type": "text", "text": "a\x00"},
                press("refund"),
                {},
            ):
                assert (await send(bad)).status_code == 422
            await send(press("yes"))
            await send({"type": "text", "text": "STOP"})
            view = (await client.get("/chat", headers=token)).json()
            assert view["status"] == "ended" and view["choices"] == []
            assert (await send({"type": "text", "text": "hi"})).status_code == 409

        audit = json.dumps([event.detail for event in await world.rows(AuditEvent)])
        for private in (*SECRETS, "Shanti", token["X-Chat-Token"], "ai-key"):
            assert private not in caplog.text + audit, private

    with_database(run)


def test_flooding_is_limited():
    async def body(world):
        app = FastAPI()
        app.include_router(router)
        app.state.sessions, app.state.tenant_id, app.state.agent = world.sessions, "t1", world.agent
        token = {"X-Chat-Token": (await world.chat()).token}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            codes = [
                (await client.post("/chat/messages", json=press("yes"), headers=token)).status_code
                for _ in range(21)
            ]
        assert codes == [202] * 20 + [429]

    chatting(body)


assert NOW.weekday() == 2  # the dates above assume a Wednesday
