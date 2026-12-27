"""Settings per brand. The TMS and the AI are fakes."""

from datetime import timedelta

import pytest
from pydantic import ValidationError

import main
from api.cases.models import RescueCase
from api.cases.schemas import PayOnline
from api.cases.service import NotAllowed, choose_resolution
from api.conversations import wording
from core import brands
from core.brands import DEFAULT, Brand, brand_rules, read
from tests.database import with_database
from tests.test_cases import TOMORROW
from tests.test_conversations import ADDRESS_TEXT, Chat, press


def test_the_file_restricts_no_real_brand():
    """Its rules are examples, so no real customer may lose an option because of them."""
    real = {name: rules for name, rules in brands.BRANDS.items() if name != "example brand"}
    assert real
    for rules in real.values():
        assert not rules.restricted and rules.languages == DEFAULT.languages
    assert brand_rules("Example Brand").restricted


def test_an_unknown_brand_gets_the_defaults_and_names_are_forgiving():
    assert brand_rules("Never Heard Of It") == DEFAULT == Brand()
    assert brand_rules("  BOAT ").tone == "friendly"
    assert DEFAULT.languages[0] == "en"


@pytest.mark.parametrize(
    "line",
    [
        'tone = "rude"',
        'actions = ["pay_online"]',
        'actions = ["reschedule", "refund"]',
        "languages = []",
        'languages = ["en", "en"]',
        'languages = ["fr"]',
        'langauges = ["en"]',
    ],
)
def test_a_mistake_in_the_file_is_refused(line):
    with pytest.raises(ValidationError):
        read(f"[Acme]\n{line}")


def test_every_sentence_that_replaces_another_exists():
    for _, instead in wording.WITHOUT.values():
        assert instead in wording.TEXT
    for tone in ("standard", "friendly", "formal"):
        assert wording.for_brand("reminder", Brand(tone=tone)) in wording.TEXT
        assert set(wording.HELLO[tone]) == set(wording.LANGUAGES)


@pytest.fixture
def branded(monkeypatch):
    def run(body, rules, **ndr):
        monkeypatch.setitem(brands.BRANDS, "plum", Brand(**rules))

        async def inner(sessions):
            world = Chat(sessions)
            await world.store(**ndr)
            await world.open()
            await body(world)

        with_database(inner)

    return run


async def buttons(world):
    from api.conversations.routes import _view, find_chat

    async with world.sessions() as session:
        chat = await world.chat()
        return [
            choice.value
            for choice in (await _view(session, *await find_chat(session, "t1", chat.token))).choices
        ]


@pytest.mark.parametrize(
    "tone, hello, reminder",
    [
        ("standard", "Hello from Dellivery.", "A quick reminder"),
        ("friendly", "Hi there", "Just checking in"),
        ("formal", "Dear customer", "This is a reminder"),
    ],
)
def test_the_tone_changes_the_greeting_and_the_reminder(branded, tone, hello, reminder):
    async def body(world):
        world.now += timedelta(minutes=46)
        await world.agent.follow_up()
        first, second = await world.bot()
        assert first.startswith(hello) and "problem with the address" in first and "STOP" in first
        assert second.startswith(reminder)

    branded(body, {"tone": tone})


NO_PAYMENT = {"actions": ["reschedule", "correct_address", "return_to_origin"]}


@pytest.mark.parametrize("message", ["Can I pay by UPI?", press("pay_online")])
def test_online_payment_can_be_switched_off(branded, message):
    async def body(world):
        assert "online" not in (await world.bot())[0]  # the reason was no cash
        assert "pay_online" not in await buttons(world) and "reschedule" in await buttons(world)
        [reply] = await world.say(message)
        assert reply.startswith("Online payment is not available")
        assert (await world.chat()).stage == "asking" and world.fake.applied == []
        await world.say("Please come tomorrow evening", "yes")
        assert "reattempt" in str(world.fake.applied) and "payment" not in str(world.fake.applied)

    branded(body, NO_PAYMENT, reason_code="COD_NOT_READY")


@pytest.mark.parametrize(
    "missing, message",
    [
        ("correct_address", ADDRESS_TEXT),
        ("correct_address", press("correct_address")),
        ("return_to_origin", press("no_longer_wants")),
        ("return_to_origin", press("did_not_order")),
    ],
)
def test_other_actions_that_are_switched_off_go_to_the_team(branded, missing, message):
    async def body(world):
        assert missing not in await buttons(world)
        [reply] = await world.say(message)
        assert reply == wording.say("handed_over", "en") and world.fake.applied == []
        [case] = await world.rows(RescueCase)
        assert (case.status, case.handoff_reason) == ("operations", "not_allowed_for_brand")

    branded(body, {"actions": list(brands.EVERY_ACTION - {missing})})


def test_the_backend_refuses_it_too_but_staff_may_make_an_exception(branded):
    async def body(world):
        choice = PayOnline(type="pay_online", date=TOMORROW, slot="morning")
        about = (world.sessions, world.tms, "t1", "NDR1", choice)
        with pytest.raises(NotAllowed, match="not_allowed_for_brand"):
            await choose_resolution(*about, actor="customer", now=world.now)
        await choose_resolution(*about, actor="operator", now=world.now)
        assert (await world.rows(RescueCase))[0].status == "writing"

    branded(body, NO_PAYMENT)


def test_stop_and_a_person_are_always_possible(branded):
    async def body(world):
        assert await buttons(world) == ["reschedule", "human"]
        assert await world.say("STOP") == [wording.say("stopped", "en")]
        assert "opt-out" in world.fake.actions()

    branded(body, {"actions": ["reschedule"]})


@pytest.mark.parametrize(
    "preferred, languages, start",
    [("ta", ["hi", "en"], "hi"), ("en", ["hi", "en"], "en"), (None, ["hi", "en"], "hi"), ("ta", None, "ta")],
)
def test_the_chat_starts_in_a_language_of_the_brand(branded, preferred, languages, start):
    async def body(world):
        assert (await world.chat()).language == start

    customer = {"name": "Asha Test", "phone": "9999988888", "preferred_language": preferred}
    branded(body, {"languages": languages} if languages else {}, customer=customer)


def test_a_language_the_brand_does_not_use(branded):
    async def body(world):
        assert await world.say("Tamil please") == ["For this order we can write in: English, Hindi."]
        await world.say("நாளை வாருங்கள்")  # understood, but answered in English
        assert (await world.chat()).language == "en"
        await world.say("Hindi please")
        assert (await world.chat()).language == "hi"

    branded(body, {"languages": ["en", "hi"]})


def test_the_app_loads_the_settings():
    assert main.app and brands.BRANDS
