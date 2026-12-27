"""Settings per brand. The TMS and the AI are fakes."""

import asyncio
from datetime import timedelta

import pytest
from pydantic import ValidationError

from api.brands.models import BrandSetting
from api.brands.service import load_rules
from api.cases.models import RescueCase
from api.cases.schemas import PayOnline
from api.cases.service import NotAllowed, choose_resolution
from api.conversations import wording
from core import brands
from core.brands import DEFAULT, Brand, brand_rules, read
from tests.database import with_database
from tests.test_cases import TOMORROW
from tests.test_conversations import ADDRESS_TEXT, Chat, press
from tests.test_operations import Desk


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


# Changing them in the console


EVERYTHING = {
    "tone": "standard",
    "actions": sorted(brands.EVERY_ACTION),
    "languages": ["en", "hi", "hinglish", "ta"],
}


@pytest.fixture
def console():
    def run(body):
        async def inner(sessions):
            world = Desk(sessions)
            await world.set_up()
            await body(world, world.as_("Asha"))

        with_database(inner)

    return run


def change(version=0, brand="Plum", **rules):
    return {"brand": brand, "version": version, "rules": EVERYTHING | rules}


def test_a_change_counts_from_the_next_message_on(console):
    async def body(world, client):
        [plum] = (await client.get("/brands")).json()["brands"]
        assert (plum["brand"], plum["version"], plum["changed_by"]) == ("Plum", 0, None)
        assert "pay_online" in await buttons(world)

        without = sorted(brands.EVERY_ACTION - {"pay_online"})
        reply = await client.post("/brands", json=change(tone="formal", actions=without))
        [plum] = reply.json()["brands"]
        assert (plum["tone"], plum["version"], plum["changed_by"]) == ("formal", 1, "Asha")
        assert "pay_online" not in await buttons(world)
        assert (await world.say("Can I pay by UPI?"))[0].startswith("Online payment is not available")

        await world.store("NDR2", awb="DLV2")
        await world.open("NDR2")
        assert (await world.bot())[-1].startswith("Dear customer")

        assert (await client.post("/brands", json=change(version=1))).status_code == 200
        assert "pay_online" in await buttons(world)
        changes = (await client.get("/brands")).json()["changes"]
        assert [entry["tone"] for entry in changes] == ["standard", "formal"]  # nothing is lost

    console(body)


def test_nobody_overwrites_a_change_they_did_not_see(console):
    async def body(world, client):
        assert (await client.post("/brands", json=change(tone="formal"))).status_code == 200
        late = await world.as_("Ben").post("/brands", json=change(tone="friendly"))
        assert (late.status_code, late.json()["detail"]) == (409, "brand_changed")
        at_once = await asyncio.gather(
            *(client.post("/brands", json=change(1, tone=tone)) for tone in ("friendly", "standard"))
        )
        assert sorted(reply.status_code for reply in at_once) == [200, 409]
        assert (await client.get("/brands")).json()["brands"][0]["version"] == 2

    console(body)


def test_saving_the_same_settings_again_is_no_change(console):
    async def body(world, client):
        await client.post("/brands", json=change(tone="formal"))
        reply = await client.post("/brands", json=change(1, tone="formal"))
        assert reply.json()["brands"][0]["version"] == 1 and len(reply.json()["changes"]) == 1

    console(body)


def test_what_cannot_be_saved(console):
    async def body(world, client):
        for wrong in (
            {"actions": ["pay_online"]},
            {"languages": []},
            {"languages": ["fr"]},
            {"tone": "rude"},
        ):
            assert (await client.post("/brands", json=change(**wrong))).status_code == 422
        assert (await client.post("/brands", json=change(brand="Nobody"))).status_code == 404
        reply = await world.as_("").post("/brands", json=change())
        assert (reply.status_code, reply.json()["detail"]) == (409, "name_needed")
        elsewhere = {"Sec-Fetch-Site": "cross-site"}
        assert (await client.post("/brands", json=change(), headers=elsewhere)).status_code == 403
        assert await world.rows(BrandSetting) == []

    console(body)


def test_the_clients_test_hooks_never_see_a_change(console):
    async def body(world, client):
        await client.post("/brands", json=change(tone="formal", actions=["reschedule"]))
        async with world.sessions() as session:
            assert (await load_rules(session, "t1", " plum ")).restricted
            assert await load_rules(session, "eval-abc", "Plum") == DEFAULT

    console(body)
