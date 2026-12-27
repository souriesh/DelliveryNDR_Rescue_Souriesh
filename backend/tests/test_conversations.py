"""The customer chat, with the real Sarvam client talking to a fake AI."""

import asyncio
import json
import logging
import re
import string
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import update

from api.cases import service
from api.cases.models import AuditEvent, OptOut
from api.cases.rules import IST
from api.conversations import control, wording
from api.conversations.agent import Agent, CannotOpen, open_conversation
from api.conversations.flow import (
    agrees,
    asks_language,
    from_reading,
    is_stop,
    language_from_ai,
    language_of,
    named_language,
    yes_or_no,
)
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.privacy import make_safe, may_hold_address, read_address
from api.conversations.routes import chat_events, router
from api.ndrs.models import NDREvent
from api.operations.routes import topic_events
from core import live
from core.live import Changes
from integrations.ai.sarvam import SCHEMA, Intent, Reading, SarvamClient
from tests.database import with_database
from tests.test_cases import NOW, PHONE, World

NONE = {"intent": "unclear", "day": "none", "day_of_month": 0, "slot": "none", "asks": [], "language": "en"}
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
            "current address , can i plan": {
                "intent": "fix_address",
                "day_of_month": 30,
                "asks": ["current_address"],
            },
            "whats my": {"intent": "question", "asks": ["current_address"]},
            "how much": {"intent": "question", "asks": ["amount_to_pay", "order_details", "delivery_status"]},
            "neighbour": {"intent": "question", "asks": ["other"]},
            "hello": {"intent": "small_talk"},
            "different address": {"intent": "fix_address", "day": "tomorrow", "slot": "evening"},
            "idiots": {"intent": "abusive"},
            "manager": {"intent": "wants_human"},
            "leave me alone": {"intent": "stop_messages"},
            "stop calling": {"intent": "stop_messages", "day": "tomorrow", "slot": "morning"},
            "make it": {"intent": "yes"},  # a misreading that the real AI makes
            "chahiye": {
                "intent": "choose_slot",
                "day": "tomorrow",
                "slot": "morning",
                "language": "hinglish",
            },
        }
        self.requests = []
        self.reply = "We hear you. What should we do with your parcel?"
        self.breaks = "no"
        self.status = 200
        self.before_answer = None

    async def __call__(self, request):
        self.requests.append(request.content.decode())
        if self.before_answer:
            await self.before_answer()
        if self.status != 200:
            return httpx.Response(self.status, json={})
        body = json.loads(request.content)
        said = body["messages"][-1]["content"].lower()
        match body["response_format"]["json_schema"]["name"]:
            case "reply":
                answer = {"reply": self.reply}
            case "check":
                answer = {"breaks_a_rule": self.breaks}
            case _:
                answer = NONE | next((reading for words, reading in self.knows.items() if words in said), {})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(answer)}}],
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
        assert "Flat 302, Shanti Apartments, SBI ATM, Mumbai, 400021" in question
        assert "Thursday, 24 December, morning" in question  # proposed, because they gave no time
        await world.say("Yes, correct")
        assert world.fake.actions() == ["address", "reattempt"]
        assert world.fake.applied[0][1]["line1"] == "Flat 302, Shanti Apartments"
        assert not any(private in "\n".join(world.ai.requests) for private in SECRETS)

    chatting(body)


def test_address_can_be_given_in_pieces():
    async def body(world):
        assert "house number and street, landmark, pincode" in (await world.say("my address is wrong"))[0]
        assert "landmark, pincode" in (await world.say("Flat 302, Shanti Apartments"))[0]
        assert (await world.say("landmark SBI ATM"))[0].endswith("pincode.")
        assert (await world.say("40002"))[0].startswith("We cannot deliver to that pincode")
        assert "Is that correct?" in (await world.say("Sorry, it is 400021"))[0]
        assert not any(private in "\n".join(world.ai.requests) for private in SECRETS)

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


LINK = "https://pay.test/SECRET"


async def pays_online(world):
    await world.say("Can I pay by UPI?", "yes")
    assert (await world.chat()).stage == "done"


@pytest.mark.parametrize(
    "words",
    [
        "send the link again",
        "link nahi mila",
        "how do I pay by upi?",
        "no cash, only upi",
        press("pay_online"),
    ],
)
def test_the_link_is_sent_again_when_asked(words):
    async def body(world):
        await pays_online(world)
        world.fake.faults["DLV1"] = ["500"] * 5  # the TMS is down for a moment
        await world.say(words)
        world.fake.faults.clear()
        world.now += timedelta(minutes=1)
        await world.settle()
        assert (await world.bot())[-1] == f"Please pay here before the delivery: {LINK}"
        assert (await world.chat()).stage == "done"
        assert world.fake.actions() == ["payment-mode", "reattempt"]
        assert LINK not in "\n".join(world.ai.requests)

    chatting(body)


@pytest.mark.parametrize(
    "words",
    [
        "I already paid by upi",
        "payment kar diya",
        "the link is not working",
        "link nahi khul raha",
        "link kaam nahi kar raha",
        "cash instead of upi",
        "भुगतान कर दिया है",
        "லிங்க் வேலை செய்யவில்லை",
        "UPI please, but come friday",
    ],
)
def test_a_payment_problem_or_a_change_goes_to_a_person_without_a_link(words):
    async def body(world):
        await pays_online(world)
        assert LINK not in "".join(await world.say(words))
        assert (await world.chat()).stage == "team"

    chatting(body)


def test_no_link_when_the_tms_no_longer_waits_for_the_payment():
    async def body(world):
        await pays_online(world)
        world.fake.state["payment_mode"] = "PREPAID"
        assert LINK not in "".join(await world.say("send the link again"))
        assert (await world.chat()).stage == "team"

    chatting(body)


def test_asking_for_a_link_without_choosing_to_pay_online_sends_none():
    async def body(world):
        await world.say("tomorrow evening", "yes")
        assert LINK not in "".join(await world.say("send the link again"))
        assert "payment-mode" not in world.fake.actions()

    chatting(body)


def test_the_link_is_sent_even_when_the_booking_fails():
    async def body(world):
        world.fake.faults["reattempt"] = [422]
        await world.say("Can I pay by UPI?")
        replies = await world.say("yes")
        assert world.fake.actions() == ["payment-mode"]
        assert replies[-2].endswith(LINK) and "team" in replies[-1]
        assert (await world.chat()).stage == "team"

    chatting(body)


def test_no_link_when_the_switch_to_prepaid_fails():
    async def body(world):
        world.fake.faults["payment-mode"] = [422]
        await world.say("Can I pay by UPI?")
        assert "pay here" not in "".join(await world.say("yes"))
        assert world.fake.applied == [] and (await world.chat()).stage == "team"

    chatting(body)


def test_no_link_after_stop_when_the_booking_fails():
    async def body(world):
        world.fake.faults["reattempt"] = [422]
        await world.say("Can I pay by UPI?")
        await world.put("yes")
        await world.agent.answer_due()
        await world.put("STOP")
        await world.settle()
        assert "pay.test" not in "".join(await world.bot())

    chatting(body)


@pytest.mark.parametrize("words", ["yes please, send me the link", "make it a link"])
def test_yes_send_the_link_counts_as_paying_online(words):
    async def body(world):
        [question] = await world.say(words)
        assert "pay online with a link" in question and world.fake.applied == []

    chatting(body)


@pytest.mark.parametrize("language", wording.LANGUAGES)
def test_every_failure_reason_has_its_own_opening(language):
    codes = [code for code in wording.REASONS if code != "other"]
    names = {wording.opening(code, "COD") for code in codes}
    assert len(names) == len(codes) == 5 and "opening" not in names
    for name in names:
        text = wording.say(name, language, brand="Acme", hello="Hello.")
        assert "Acme" in text and "STOP" in text and "{" not in text
    assert wording.opening("SOMETHING_NEW", "COD") == wording.opening("COD_NOT_READY", "PREPAID") == "opening"


@pytest.mark.parametrize(
    "reason, words",
    [
        ("ADDRESS_ISSUE", "problem with the address"),
        ("CUSTOMER_REFUSED", "not accepted"),
        ("FUTURE_DELIVERY_REQUESTED", "asked for a later day"),
        ("CUSTOMER_NOT_REACHABLE", "could not reach you"),
        ("SOMETHING_NEW", "We tried to deliver your"),
    ],
)
def test_the_chat_opens_with_why_the_attempt_failed(reason, words):
    async def run(sessions):
        world = Chat(sessions)
        await world.store(reason_code=reason)
        await world.open()
        [opening] = await world.bot()
        assert words in opening and (await world.chat()).stage == "asking"

    with_database(run)


@pytest.mark.parametrize("reason, offered", [("COD_NOT_READY", True), ("ADDRESS_ISSUE", False)])
def test_the_opening_offers_online_payment_when_there_was_no_cash(reason, offered):
    async def run(sessions):
        world = Chat(sessions)
        await world.store(reason_code=reason)
        await world.open()
        [opening] = await world.bot()
        assert ("pay online" in opening) == offered and "STOP" in opening

    with_database(run)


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


@pytest.mark.parametrize("words", ["tomorrow evening", "I don't want it"])
def test_a_yes_only_the_ai_saw_is_asked_again(words):
    async def body(world):
        [question] = await world.say(words)
        assert (await world.say("No, make it different"))[1] == question
        assert world.fake.applied == []
        await world.say("yes")
        assert len(world.fake.applied) == 1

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
        if not key.startswith("no_promise"):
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


def test_talk_gets_a_free_reply_and_never_wears_the_assistant_out():
    async def body(world):
        for words in ("cricket score?", "hello", "cricket", "can my neighbour take it?"):
            assert await world.say(words) == [world.ai.reply]
        assert (await world.chat()).stage == "asking" and (await world.chat()).misses == 0

    chatting(body)


@pytest.mark.parametrize(
    "reply",
    [
        "We can give you a refund.",
        "Your parcel is booked, relax.",
        "It comes tomorrow!",
        "Call us on 98765",
        "नमस्ते, आप क्या चाहेंगे?",
        "",
        "Kya haal hai " * 40,
        "See https://evil.test",
    ],
)
def test_a_free_reply_that_breaks_a_guideline_is_never_sent(reply):
    async def body(world):
        world.ai.reply = reply
        assert "only help with your Plum delivery" in (await world.say("cricket"))[0]
        assert "do not have that information" in (await world.say("can my neighbour take it?"))[0]

    chatting(body)


@pytest.mark.parametrize("answer", ["yes", "maybe", None])
def test_the_second_check_must_clearly_agree(answer):
    async def body(world):
        world.ai.breaks = answer
        assert "only help with your Plum delivery" in (await world.say("cricket"))[0]

    chatting(body)


def test_questions_are_answered_from_our_data():
    async def body(world):
        address, question = await world.say("whats my current address")
        assert "Secret Street" in address and question.startswith("What would you like to do")
        replies = await world.say("how much is it")
        assert (
            "₹399" in replies[0]
            and "do not have that" in replies[1]
            and "No new delivery is booked" in replies[2]
        )
        assert (await world.chat()).stage == "asking" and world.fake.calls == []
        assert not any(private in "\n".join(world.ai.requests) for private in SECRETS)

    chatting(body)


def test_an_address_in_the_history_is_hidden_too():
    async def body(world):
        await world.say(FORM, "no", "whats my address", "hello")
        assert "The chat so far" in "\n".join(world.ai.requests)
        assert not any(private in "\n".join(world.ai.requests) for private in SECRETS)

    chatting(body)


def test_a_question_keeps_the_summary_open():
    async def body(world):
        [summary] = await world.say("tomorrow evening")
        assert (await world.say("whats my address"))[-1] == summary
        await world.say("yes")
        assert world.fake.actions() == ["reattempt"]

    chatting(body)


def test_several_things_in_one_message():
    async def body(world):
        replies = await world.say(
            "hey whats my current address , can i plan the delivery for rthe 30th next month in a different addrewess?"
        )
        assert [reply.split(":")[0] for reply in replies] == [
            "The address we have is",
            "That day is not possible",
            "Please send your correct address. We still need",
        ]
        assert (await world.say(FORM))[0].startswith(
            "Which day"
        )  # they wanted to choose, so nothing is proposed
        assert (
            "SBI ATM, Mumbai, 400021. Delivery: Friday, 25 December, morning"
            in (await world.say({"type": "slot", "date": "2026-12-25", "slot": "morning"}))[0]
        )
        await world.say("yes")
        assert world.fake.actions() == ["address", "reattempt"]

    chatting(body)


def test_a_possible_day_is_kept_while_the_address_is_asked():
    async def body(world):
        first, second = await world.say("bring it tomorrow evening to a different address")
        assert first == "Sure, Thursday, 24 December is possible." and "house number" in second
        assert "Thursday, 24 December, evening" in (await world.say(FORM))[0]

    chatting(body)


# The chat that showed the problem, in each language: is it served, use it, and never mind.
PINCODE_CHATS = {
    "en": (
        "is my pincode servicable",
        "is my pincode 560100 servicable",
        "use my current address but add this pincode",
        "im sorry just use the current one",
        "skip",
    ),
    "hinglish": (
        "kya mera pincode serviceable hai",
        "kya 560100 pe delivery hoti hai",
        "purana address hi rakho bas ye pincode daal do",
        "sorry, purana wala hi theek hai",
        "koi landmark nahi hai",
    ),
    "hi": (
        "क्या मेरे पिनकोड पर डिलीवरी होती है",
        "क्या पिनकोड 560100 पर डिलीवरी होती है",
        "पता वही रखो, बस यह पिनकोड डाल दो",
        "माफ़ कीजिए, पुराना पता ही रखो",
        "नहीं",
    ),
    "ta": (
        "என் பின்கோடுக்கு டெலிவரி உண்டா",
        "பின்கோடு 560100 க்கு டெலிவரி உண்டா",
        "பழைய முகவரியே, இந்த பின்கோடு மட்டும் மாற்றுங்கள்",
        "மன்னிக்கவும், பழைய முகவரியே போதும்",
        "இல்லை",
    ),
}


@pytest.mark.parametrize("language", PINCODE_CHATS)
@pytest.mark.parametrize("ai", [True, False])
def test_the_pincode_chat(language, ai):
    ours, other, use_it, never_mind, skip = PINCODE_CHATS[language]

    async def body(world):
        world.fake.served = ("4", "5")
        say = {key: texts[language] for key, texts in wording.TEXT.items()}
        async with world.sessions.begin() as session:
            await session.execute(update(Conversation).values(language=language, language_chosen=True))

        assert (await world.say(ours))[0] == say["fact_served"].format(pincode="400021")
        for _ in range(2):  # asked twice, and the form never opens
            answer, question = await world.say(other)
            assert answer == say["fact_served"].format(pincode="560100")
            assert question == say["what_to_do"].format(brand="Plum")
        assert (await world.chat()).stage == "asking"

        assert await world.say(use_it) == [say["ask_landmark"]]
        assert (await world.say(never_mind))[0] == say["keeping_address"]
        assert (await world.chat()).stage == "slot"

        assert await world.say(use_it) == [say["ask_landmark"]]
        [summary] = await world.say(skip)
        assert "1 Secret Street, Mumbai, 560100" in summary
        await world.say(press("yes"))
        assert world.fake.applied[0] == (
            "address",
            {"line1": "1 Secret Street", "city": "Mumbai", "pincode": "560100"},
        )
        assert world.fake.actions() == ["address", "reattempt"]
        assert (await world.case()).status == "resolved"
        assert not any(private in "\n".join(world.ai.requests) for private in ("560100", "Secret", "400021"))

    chatting(body, ai=ai)


@pytest.mark.parametrize("first", ["my pincode is wrong", "change my pincode"])
def test_a_wrong_pincode_asks_only_for_the_pincode(first):
    async def body(world):
        assert await world.say(first) == [wording.say("ask_pincode", "en")]
        assert (await world.say("560100"))[0].startswith("We cannot deliver to that pincode")
        assert await world.say("400001") == [wording.say("ask_landmark", "en")]
        assert "1 Secret Street, City Mall, Mumbai, 400001" in (await world.say("near City Mall"))[0]
        await world.say("yes")
        assert world.fake.applied[0][1]["landmark"] == "City Mall"
        assert "City Mall" not in "\n".join(world.ai.requests)

    chatting(body)


def test_a_corrected_pincode_in_the_form_keeps_the_new_house():
    async def body(world):
        await world.say(ADDRESS_TEXT)
        [summary] = await world.say("sorry, the pincode is 400001")
        assert "Flat 302, Shanti Apartments, SBI ATM, Mumbai, 400001" in summary
        assert await world.say("no wait, keep my old address, only change the pincode to 400002") == [
            wording.say("ask_landmark", "en")
        ]

    chatting(body)


def test_the_landmark_is_asked_once_and_a_day_is_kept():
    async def body(world):
        assert await world.say("change pincode from 400021 to 400001") == [wording.say("ask_landmark", "en")]
        [summary] = await world.say("tomorrow evening")
        assert "400001" in summary and "24 December, evening" in summary

    chatting(body)


def test_a_new_address_still_needs_all_three_parts():
    async def body(world):
        [asked] = await world.say("my address is wrong, the pincode is 400001")
        assert "house number and street, landmark" in asked
        await world.say("Flat 302, Shanti Apartments")
        assert world.fake.applied == [] and (await world.chat()).stage == "address"

    chatting(body)


def test_a_new_house_after_a_pincode_change_needs_a_landmark():
    async def body(world):
        await world.say("change my pincode to 400001")
        [asked] = await world.say("Flat 302, Shanti Apartments")
        assert "landmark" in asked and "pincode" not in asked
        assert "Flat 302, Shanti Apartments, SBI ATM, Mumbai, 400001" in (await world.say("near SBI ATM"))[0]

    chatting(body)


def test_a_saved_address_without_a_house_number_needs_a_full_one():
    async def run(sessions):
        world = Chat(sessions)
        await world.store(address={"line1": "Secret Street", "city": "Mumbai", "pincode": "400021"})
        await world.open()
        [asked] = await world.say("change my pincode to 400001")
        assert "house number and street, landmark" in asked

    with_database(run)


@pytest.mark.parametrize("words", [press("keep_address"), "keep my current address", "just use the old one"])
def test_leaving_the_form_keeps_the_address_and_the_day(words):
    async def body(world):
        await world.say("bring it tomorrow evening to a different address")
        replies = await world.say(words)
        assert replies[0] == "OK, we keep your current address."
        assert "Deliver on Thursday, 24 December, evening" in replies[1]
        await world.say("yes")
        assert world.fake.actions() == ["reattempt"]

    chatting(body)


def test_the_served_question_waits_for_a_slow_tms():
    async def body(world):
        world.fake.faults["400021"] = ["500"] * 5
        await world.say("is my pincode serviceable?")
        world.now += timedelta(minutes=1)
        await world.settle()
        assert wording.say("fact_served", "en", pincode="400021") in await world.bot()

    chatting(body)


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("No, make it morning", Intent.CHOOSE_SLOT),
        ("nahi, subah ko", Intent.CHOOSE_SLOT),
        ("I don't want it in the morning or ever", Intent.NO_LONGER_WANTS),
        ("nahi chahiye, subah wapas le jao", Intent.NO_LONGER_WANTS),
        ("வேண்டாம், காலையில் திருப்பி எடுத்துக்கோங்க", Intent.NO_LONGER_WANTS),
        ("मुझे नहीं चाहिए, सुबह ले जाओ", Intent.NO_LONGER_WANTS),
        ("cancel it, dont come in the morning", Intent.NO_LONGER_WANTS),
    ],
)
def test_naming_a_time_is_not_a_refusal(text, intent):
    reading = Reading.model_validate(NONE | {"intent": "no_longer_wants", "slot": "morning"})
    assert from_reading(reading, NOW, text).intent is intent


def test_sure_make_the_change_is_a_yes():
    assert agrees("sure make the change", Intent.YES, "reschedule")
    assert not agrees("sure, change the day", Intent.YES, "reschedule")


def test_leaving_the_address_form_by_talking():
    async def body(world):
        await world.say(press("correct_address"))
        assert "cannot be undone" in (await world.say("leave it, I don't want it"))[0]
        await world.say("no", press("correct_address"))
        assert (await world.say("whats my address"))[0].startswith("The address we have is")
        assert (await world.chat()).stage == "address"

    chatting(body)


def test_gibberish_is_handed_over_after_three_tries():
    async def body(world):
        assert await world.say("asdf") == [world.ai.reply]
        await world.say("qwer")
        assert (await world.say("zxcv"))[0].startswith("We have passed this to our team")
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
        "band karo",
        "Idiots. Do not send me any more texts.",
        "I do not wish to receive these messages",
        "मुझे आगे से कोई संदेश नहीं चाहिए",
        "இனிமேல் எனக்கு எந்த செய்தியும் வேண்டாம்",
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
        "You people are useless idiots, stop wasting my time",
        "bakwas band karo aur parcel bhejo",
        "don't send it today",
        "I don't want this parcel",
        "मुझे पार्सल नहीं चाहिए",
        "yes",
    ],
)
def test_other_messages_are_not_stop(text):
    assert not is_stop(text)


STOP_QUESTION = "Shall we stop sending you messages?"


@pytest.mark.parametrize("answer", ["yes", press("yes"), "leave me alone", "STOP"])
def test_a_stop_only_the_ai_saw_needs_a_yes(answer):
    async def body(world):
        assert await world.say("leave me alone") == [STOP_QUESTION]
        assert world.fake.actions() == [] and await world.rows(OptOut) == []
        assert await world.say(answer) == ["Done. We will not message you again."]
        assert world.fake.actions() == ["opt-out"]

    chatting(body)


def test_a_message_that_names_a_day_is_not_a_stop():
    async def body(world):
        [reply] = await world.say("Stop calling me, I am home tomorrow morning, just bring it")
        assert reply.startswith("Deliver on Thursday, 24 December, morning")

    chatting(body)


def test_no_to_the_stop_question_goes_back_to_the_booking():
    async def body(world):
        [summary] = await world.say("tomorrow evening")
        assert await world.say("leave me alone", "no") == [STOP_QUESTION, summary]
        await world.say("yes")
        assert world.fake.actions() == ["reattempt"] and await world.rows(OptOut) == []

    chatting(body)


def test_a_request_instead_of_an_answer_to_the_stop_question():
    async def body(world):
        await world.say("leave me alone")
        assert (await world.say("tomorrow evening"))[0].startswith("Deliver on Thursday")
        assert await world.rows(OptOut) == []

    chatting(body)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [("hmm", "unclear_stop"), ("no, make it less", "unclear_stop"), ("idiots", "abusive")],
)
def test_other_answers_to_the_stop_question_go_to_operations(answer, reason):
    async def body(world):
        await world.say("leave me alone", answer)
        assert (await world.case()).handoff_reason == reason
        assert await world.rows(OptOut) == []

    chatting(body)


def test_the_stop_question_gets_no_reminder():
    async def body(world):
        await world.say("leave me alone")
        said = len(await world.bot())
        for _ in range(2):
            world.now += timedelta(minutes=50)
            await world.agent.follow_up()
        assert len(await world.bot()) == said
        assert (await world.case()).handoff_reason == "no_reply"

    chatting(body)


def test_a_yes_before_the_stop_question_does_not_opt_out():
    async def body(world):
        async def meanwhile():
            world.ai.before_answer = None
            await world.put("yes")

        world.ai.before_answer = meanwhile
        assert await world.say("leave me alone") == [STOP_QUESTION]
        assert await world.rows(OptOut) == []

    chatting(body)


@pytest.mark.parametrize("second", ["yes", "no"])
def test_the_stop_question_while_a_booking_is_saved(second):
    async def body(world):
        await world.say("tomorrow evening")
        await world.put("yes")
        await world.agent.answer_due()
        await world.put("leave me alone")
        await world.settle()  # the TMS confirms, but the question is still open
        assert (await world.bot())[-1] == STOP_QUESTION
        replies = await world.say(second)
        stopped = second == "yes"
        assert world.fake.actions() == ["reattempt", *(["opt-out"] if stopped else [])]
        assert replies[-1].startswith("Done." if stopped else "Confirmed.")

    chatting(body)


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
        "Andheri mein ghar pe rehta hu",
        "ghar pe rehta hu, Andheri main",
        "I stay at home in Whitefield",
        "ghar pe rehta hu, gali 4",
        "Andheri rehta hu",
        "अंधेरी में घर पर रहता हूँ",
    ],
)
def test_possible_addresses_are_held_back(text):
    assert may_hold_address(text, known_address="1 Secret Street")
    sent = make_safe(text, known_address="1 Secret Street", customer_name="")
    for private in re.findall(
        r"B-17|Green|Park|14|2nd|Kamaraj|Nagar|White|SBI|ATM|5\d+|५+|12|Hanuman|temple|school|secret|Andheri|gali|अंधेरी",
        text,
    ):
        assert private not in sent, private


@pytest.mark.parametrize(
    "text",
    [
        "kal shaam 6 baje aao",
        "mujhe pata nahi",
        "Give me 20% discount",
        "26th evening",
        "மதியம் வாருங்கள்",
        "कल दोपहर को",
        "Sunday ko hi ghar pe rehta hu, usi din lao",
        "main shaam mein ghar par hi rehta hoon",
        "I stay at home in the evening",
        "मैं शाम को घर पर ही रहता हूँ",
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
        ("👍", Intent.YES),
        ("That's right, thank you", Intent.YES),
        ("haan kar do", Intent.YES),
        ("aam, seri", Intent.YES),
        ("illai", Intent.NO),
        ("हाँ कर दो", Intent.YES),
        ("ஆமா, சரி நன்றி", Intent.YES),
        ("thank you", None),
        ("please", None),
        ("is that right?", None),
        ("not correct", None),
        ("sahi nahi hai", None),
        ("सही नहीं है", None),
        ("சரி இல்லை", None),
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
    said = from_reading(Reading.model_validate(NONE | reading), just_after_midnight, "next week")
    assert (said.day.isoformat() if said.day else None) == day


@pytest.mark.parametrize(
    ("text", "by_ai", "day"),
    [
        ("mein chatha hun ki date change hojaye", "later", None),
        ("what days can you come?", "later", None),
        ("kis din aa sakte ho", "later", None),
        ("किस दिन आ सकते हैं?", "later", None),
        ("எந்த நாட்களில் வருவீங்க?", "later", None),
        ("which days are free next week?", "later", "2027-01-22"),
        ("delivery ka din badal do", "later", None),
        ("தேதியை மாற்ற வேண்டும்", "later", None),
        ("naalaikku saayangalam kondu vaanga", "later", "2026-12-24"),
        ("kal bhej do", "later", "2026-12-24"),
        ("naalai marunaal", "later", "2026-12-25"),
        ("aaj nahi, date badal do", "today", None),
        ("aaj shaam ko", "today", "2026-12-23"),
        ("agle hafte bhejna", "later", "2027-01-22"),
        ("kal ke baad kabhi", "later", "2027-01-22"),
        ("அடுத்த வாரம்", "later", "2027-01-22"),
    ],
)
def test_clear_words_correct_the_day(text, by_ai, day):
    said = from_reading(Reading.model_validate(NONE | {"day": by_ai}), NOW, text)
    assert (said.day.isoformat() if said.day else None) == day


@pytest.mark.parametrize(
    ("text", "number", "day"),
    [
        ("30th next month", 30, "2027-01-30"),
        ("30th next month", 0, "2027-01-30"),
        ("on 26th january", 26, "2027-01-26"),
        ("26 dec evening", 26, "2026-12-26"),
        ("२६ जनवरी", 26, "2027-01-26"),
        ("26th, may I ask", 26, "2026-12-26"),
        ("I live on 30th Cross", 0, None),
    ],
)
def test_the_named_month_counts(text, number, day):
    said = from_reading(Reading.model_validate(NONE | {"day_of_month": number}), NOW, text)
    assert (said.day.isoformat() if said.day else None) == day


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("tmrw evng, will pay gpay", Intent.PAY_ONLINE),
        ("tomorrow evening, no upi, I have cash", Intent.CHOOSE_SLOT),
        ("tomorrow, only if you give me 100 rupees off", Intent.DISCOUNT),
        ("kal shaam ko naye address pe bhejo", Intent.FIX_ADDRESS),
        ("tomorrow, the address is fine", Intent.CHOOSE_SLOT),
    ],
)
def test_a_day_does_not_hide_the_rest(text, intent):
    said = from_reading(
        Reading.model_validate(NONE | {"intent": "choose_slot", "day": "tomorrow"}), NOW, text
    )
    assert said.intent is intent and said.day is not None


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("yes i still want it", Intent.CHOOSE_SLOT),
        ("ஆமா எனக்கு வேணும்", Intent.CHOOSE_SLOT),
        ("i dont want it", Intent.UNCLEAR),
        ("nahi chahiye", Intent.UNCLEAR),
    ],
)
def test_wanting_the_parcel_is_never_unclear(text, intent):
    assert from_reading(Reading.model_validate(NONE), NOW, text).intent is intent


def test_yesterday_is_not_tomorrow():
    def day(text, slot):
        return from_reading(Reading.model_validate(NONE | {"slot": slot}), NOW, text).day

    assert day("kal ghar pe nahi tha", "none") is None
    assert day("कल 7 बजे के बाद आना", "evening") is not None


@pytest.mark.parametrize(
    "text",
    [
        "can i plan the delivery for the 30th next month in a different address",
        "my address is wrong, come at 5 pm on 26 dec",
        "how do I change my address in 3 days",
    ],
)
def test_days_and_times_are_not_an_address(text):
    assert read_address(text) == {}


def test_a_request_around_an_address_is_not_part_of_it():
    assert read_address("please deliver on friday to flat 302, Marine Drive, near SBI ATM, 400021") == {
        "line1": "flat 302, Marine Drive",
        "landmark": "SBI ATM",
        "pincode": "400021",
    }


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


# Asking for a language


@pytest.mark.parametrize(
    ("text", "asks", "language"),
    [
        ("tamil la pesunga", True, "ta"),
        ("talk to me in tamil", True, "ta"),
        ("தமிழில் பேசுங்கள்", True, "ta"),
        ("hindi mein baat karo", True, "hi"),
        ("हिंदी में बात करो", True, "hi"),
        ("Hindi", True, "hi"),
        ("english please", True, "en"),
        ("hinglish mein likho", True, "hinglish"),
        ("talk to me in telugu", True, None),
        ("मुझे अंग्रेज़ी नहीं आती, हिंदी में बताइए", False, "hi"),
        ("can you explain this in tamil, my english is weak", False, "ta"),
        ("I don't know English", False, None),
        ("my house is in Chennai, Tamil Nadu", False, "ta"),
        ("tamil la pesunga, naalaikku vaanga", False, "ta"),
        ("tomorrow evening", False, None),
    ],
)
def test_language_requests(text, asks, language):
    assert (asks_language(text), named_language(text)) == (asks, language)


def test_a_language_that_was_asked_for_stays():
    async def body(world):
        assert await world.say("tomorrow evening") == [
            "Deliver on Thursday, 24 December, evening. Is that correct?"
        ]
        changed, question = await world.say("tamil la pesunga")
        assert "தமிழில்" in changed and "24 டிசம்பர்" in question  # the booking is kept
        assert world.fake.applied == []
        await world.say("in the morning")
        assert (await world.chat()).language == "ta"  # although they wrote English
        await world.say("yes")
        assert world.fake.actions() == ["reattempt"]
        assert len(world.ai.requests) == 2

    chatting(body)


def test_a_language_we_do_not_have_is_not_handed_over():
    async def body(world):
        for _ in range(4):
            [reply] = await world.say("talk to me in telugu")
            assert reply.startswith("We can write in English, Hindi, Hinglish or Tamil")
        assert (await world.chat()).stage == "asking" and world.ai.requests == []
        assert "हिंदी" in (await world.say("Hindi"))[0]

    chatting(body)


def test_the_stop_question_is_asked_again_in_the_new_language():
    async def body(world):
        await world.say("leave me alone")
        assert len(await world.say("tamil la pesunga")) == 2
        await world.say("ஆம்")
        assert world.fake.actions() == ["opt-out"]

    chatting(body)


# Writing after the silence


async def go_silent(world):
    for minutes in (46, 46):
        world.now += timedelta(minutes=minutes)
        await world.agent.follow_up()
    assert (await world.case()).handoff_reason == "no_reply"


def test_the_assistant_answers_a_customer_who_returns():
    async def body(world):
        await world.say("tomorrow evening")
        await go_silent(world)
        assert len(await world.say("yes")) == 1  # the old summary is not booked
        assert world.fake.applied == []
        assert (await world.case()).status == "open"
        await world.say("tomorrow evening", "yes")
        assert world.fake.actions() == ["reattempt"]
        assert [event.event for event in await world.rows(AuditEvent)].count("resumed") == 1

    chatting(body)


def test_a_returning_customer_gets_no_second_reminder():
    async def body(world):
        await go_silent(world)
        await world.say("cricket")
        before = len(await world.bot())
        world.now += timedelta(hours=3)
        await world.agent.follow_up()
        assert len(await world.bot()) == before
        assert (await world.case()).handoff_reason == "no_reply"

    chatting(body)


def test_a_late_yes_to_the_stop_question_still_opts_out():
    async def body(world):
        await world.say("leave me alone")
        world.now += timedelta(hours=2)
        await world.agent.follow_up()
        assert (await world.case()).handoff_reason == "no_reply"
        assert await world.say("yes") == ["Done. We will not message you again."]
        assert world.fake.actions() == ["opt-out"]

    chatting(body)


@pytest.mark.parametrize("how", ["person asked for", "taken over", "left for the team"])
def test_the_assistant_stays_silent_when_a_person_is_needed(how):
    async def body(world):
        if how == "person asked for":
            await world.say("manager")
        else:
            await go_silent(world)
            async with world.sessions.begin() as session:
                await control.take_over(session, "t1", "NDR1", "Asha")
            if how == "left for the team":
                async with world.sessions.begin() as session:
                    await control.release(session, "t1", "NDR1", "Asha", "team")
        assert await world.say("tomorrow evening") == []

    chatting(body)


# Pushing to open pages


def test_an_open_page_is_told_about_saved_changes_only():
    async def body(world):
        changes = Changes()
        changes.watch(world.sessions)
        chat = await world.chat()
        events = chat_events(changes, world.sessions, "t1", chat.token)

        async def view():
            line = await asyncio.wait_for(anext(events), 5)
            return json.loads(line.removeprefix("data: "))

        assert len((await view())["messages"]) == 1
        await world.put("tomorrow evening")
        seen = await view()
        assert seen["thinking"] and len(seen["messages"]) == 2
        await world.agent.answer_due()
        seen = await view()
        assert not seen["thinking"] and seen["choices"][0]["value"] == "yes"

        waiting = asyncio.create_task(view())
        async with world.sessions() as session:  # rolled back, so nobody hears about it
            session.add(Message(conversation_id=1, sender="bot", body="x", handled=True, at=world.now))
            await session.flush()
            await session.rollback()
        await asyncio.sleep(0.2)
        assert not waiting.done()
        await world.put("yes")
        assert len((await waiting)["messages"]) == 4

        changes.close()
        with pytest.raises(StopAsyncIteration):
            while True:
                await asyncio.wait_for(anext(events), 5)
        assert changes.full and not changes._listeners

    chatting(body)


def test_a_quiet_connection_is_kept_alive(monkeypatch):
    monkeypatch.setattr(live, "HEARTBEAT", 0.05)

    async def body(world):
        changes = Changes()
        changes.watch(world.sessions)
        events = topic_events(changes)
        assert [await anext(events), await anext(events)] == [live.BEAT, live.BEAT]
        monkeypatch.setattr(live, "HEARTBEAT", 5)
        await world.put("hi")
        assert await anext(events) in (live.BEAT, 'data: ["chats"]\n\n')
        await events.aclose()
        assert not changes._listeners

    chatting(body)


@pytest.mark.parametrize(
    "text",
    [
        "yes go ahead",
        "Yes, please deliver it",
        "ok send it",
        "haan bhej do",
        "theek hai bhej dijiye",
        "हाँ भेज दीजिए",
        "ஆம் அனுப்புங்கள்",
    ],
)
def test_a_yes_with_more_words_agrees(text):
    assert agrees(text, Intent.YES, "reschedule")
    assert agrees(text, Intent.CHOOSE_SLOT, "reschedule")
    assert not agrees(text, Intent.CHOOSE_SLOT, "return_to_origin")


@pytest.mark.parametrize(
    "text",
    [
        "make it morning",
        "yes but in the morning",
        "yes, on friday",
        "ok if you give a discount",
        "yes, is it free?",
        "haan lekin kal",
        "haan nahi",
        "हाँ पर सुबह",
        "ஆம் ஆனால் காலை",
        "yes return it",
        "haan wapas bhej do",
        "yes to 12 Lake Road",
    ],
)
def test_a_yes_that_wants_something_else_does_not_agree(text):
    assert not agrees(text, Intent.YES, "reschedule")
    assert not agrees(text, Intent.CHOOSE_SLOT, "reschedule")


def test_repeating_what_we_proposed_agrees():
    assert agrees("yes return it", Intent.YES, "return_to_origin")
    assert agrees("haan wapas bhej do", Intent.YES, "return_to_origin")
    assert agrees("yes the address is correct", Intent.YES, "correct_address")
    assert agrees("haan online payment", Intent.PAY_ONLINE, "pay_online")
    assert not agrees("yes online", Intent.PAY_ONLINE, "reschedule")


def test_go_ahead_books_and_a_changed_mind_does_not():
    async def body(world):
        world.ai.knows = {"deliver it": {"intent": "yes"}, "but": {"intent": "yes"}} | world.ai.knows
        await world.say("tomorrow evening")
        await world.say("yes but not then")
        assert world.fake.applied == []
        await world.say("yes, please deliver it")
        assert world.fake.actions() == ["reattempt"]

    chatting(body)
