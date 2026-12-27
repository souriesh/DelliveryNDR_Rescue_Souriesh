"""Taking over a chat, and the pilot numbers. The TMS and the AI are fakes."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import update

import main
from api.cases import service
from api.cases.models import AuditEvent, OptOut, RescueCase, TMSOperation
from api.cases.rules import IST, available_slots
from api.cases.service import NotAllowed
from api.conversations import control
from api.conversations.models import Conversation, Message
from api.operations.metrics import booking_outcome, load_metrics
from api.operations.models import ShipmentCheck
from api.operations.outcomes import OutcomeTracker
from tests.database import with_database
from tests.test_cases import OTHER_SLOT, PHONE, RESCHEDULE, RTO, TOMORROW
from tests.test_conversations import Chat, press


class Desk(Chat):
    """The real app with every router, on top of the fakes."""

    async def set_up(self):
        await self.store()
        await self.open()
        self.asha, self.ben = "Asha", "Ben"
        state = main.app.state
        state.sessions, state.tenant_id, state.tms = self.sessions, "t1", self.tms
        state.agent, state.writer = self.agent, self.writer
        state.delivered_statuses, state.human_cost_per_chat = frozenset(), None

    def as_(self, name):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="https://test",
            headers={"X-Operator": quote(name)},
        )

    async def take(self, operator=None, **options):
        async with self.sessions.begin() as session:
            await control.take_over(session, "t1", "NDR1", operator or self.asha, **options)

    async def release(self, to, operator=None):
        async with self.sessions.begin() as session:
            await control.release(session, "t1", "NDR1", operator or self.asha, to)

    async def write(self, text, operator=None, client_id=None):
        async with self.sessions.begin() as session:
            await control.send(session, "t1", "NDR1", operator or self.asha, text, client_id or str(uuid4()))

    async def metrics(self, delivered=(), human=None):
        async with self.sessions() as session:
            return await load_metrics(
                session,
                "t1",
                self.now,
                delivered=frozenset(delivered),
                human_cost_per_chat=human,
                waiting=0,
            )

    async def events(self):
        return [(event.event, event.operator) for event in await self.rows(AuditEvent)]


@pytest.fixture
def desk():
    def run(body):
        async def inner(sessions):
            world = Desk(sessions)
            await world.set_up()
            await body(world)

        with_database(inner)

    return run


# Requests


def test_requests_from_other_websites_are_refused(desk):
    async def body(world):
        client = world.as_("Asha")
        for site, code in (("cross-site", 403), ("same-site", 403), ("same-origin", 202)):
            reply = await client.post("/cases/NDR1/opt-out", headers={"Sec-Fetch-Site": site})
            assert reply.status_code == code, site
        reply = await client.get("/cases", headers={"Origin": "https://evil.test"})
        assert "access-control-allow-origin" not in reply.headers

    desk(body)


def test_a_name_is_needed_to_take_over_and_only_labels(desk):
    async def body(world):
        url = "/operations/conversations/NDR1"
        for name in ("", "  ", "\x00"):
            reply = await world.as_(name).post(f"{url}/take-over", json={})
            assert (reply.status_code, reply.json()["detail"]) == (409, "name_needed")
        assert (await world.as_("x" * 101).post(f"{url}/take-over", json={})).status_code == 422
        assert (await world.as_("").get(url)).status_code == 200  # reading needs no name
        reply = await world.as_("  ஆஷா   Rao ").post(f"{url}/take-over", json={})
        assert reply.json()["owner"] == "ஆஷா Rao"
        assert (await world.as_("ஆஷா Rao").post(f"{url}/release", json={"to": "team"})).status_code == 200

    desk(body)


# Taking over


def test_takeover_silences_the_assistant(desk):
    async def body(world):
        await world.take()
        assert await world.say("Please come tomorrow evening", press("reschedule")) == []
        assert world.ai.requests == [] and world.fake.applied == []
        world.now += timedelta(hours=5)  # neither a reminder nor the 90-minute handover
        await world.agent.follow_up()
        await world.agent.follow_up()
        assert len(await world.bot()) == 1 and await world.rows(RescueCase) == []
        assert all(message.handled for message in await world.rows(Message))
        assert await world.events() == [("taken_over", world.asha)]

    desk(body)


@pytest.mark.parametrize("given_back", [False, True])
def test_an_answer_in_progress_is_dropped(desk, given_back):
    """The AI is still thinking when the operator takes the chat, and perhaps returns it."""

    async def body(world):
        async def meanwhile():
            world.ai.before_answer = None
            await world.take()
            await world.write("Hello, this is Asha.")
            if given_back:
                await world.release("assistant")

        world.ai.before_answer = meanwhile
        replies = await world.say("Please come tomorrow evening")
        if given_back:  # understood afresh by the assistant, once
            assert len(replies) == 1 and len(world.ai.requests) == 2
        else:
            assert replies == [] and (await world.chat()).stage == "asking"
            assert (await world.chat()).draft == {}

    desk(body)


@pytest.mark.parametrize("words", ["yes", "I want your manager"])
def test_takeover_between_deciding_and_acting(desk, words, monkeypatch):
    """A yes must not book, and a handover must not happen, once a person has the chat."""

    async def body(world):
        await world.say("Please come tomorrow evening")
        original = world.agent._apply

        async def late(*args, **kwargs):
            monkeypatch.setattr(world.agent, "_apply", original)
            await world.take()
            return await original(*args, **kwargs)

        monkeypatch.setattr(world.agent, "_apply", late)
        before = len(await world.bot())
        await world.say(words)
        assert len(await world.bot()) == before
        assert await world.rows(TMSOperation) == [] and await world.rows(RescueCase) == []

    desk(body)


def test_takeover_racing_with_answers_never_leaves_a_late_reply(desk):
    async def body(world):
        for _ in range(12):
            await world.put(press("reschedule"))
            await asyncio.gather(world.agent.answer_due(), world.take())
            owned_from = max(message.id for message in await world.rows(Message))
            await world.put(press("no"))
            await world.settle()
            late = [m for m in await world.rows(Message) if m.id > owned_from and m.sender == "bot"]
            assert late == []
            await world.release("assistant")

    desk(body)


def test_a_booking_that_was_already_sent_is_not_announced_by_the_assistant(desk):
    async def body(world):
        await world.say("Please come tomorrow evening")
        await world.put("yes")
        await world.agent.answer_due()
        said = len(await world.bot())
        await world.take()
        await world.writer.run_due()
        await world.agent.report_outcomes()
        assert world.fake.actions() == ["reattempt"]  # the customer had agreed before the takeover
        assert len(await world.bot()) == said and (await world.chat()).stage == "done"

    desk(body)


def test_a_slow_tms_does_not_speak_after_takeover(desk):
    async def body(world):
        await world.say(press("correct_address"))
        world.fake.faults["400021"] = ["500"] * 5
        await world.put("Flat 302, Shanti Apartments, near SBI ATM, 400021")
        original = world.agent._wait_for_tms

        async def late(conversation_id):
            await world.take()
            await original(conversation_id)

        world.agent._wait_for_tms = late
        said = len(await world.bot())
        await world.settle()
        assert len(await world.bot()) == said and (await world.chat()).retry_at is None

    desk(body)


def test_only_one_of_many_operators_gets_the_chat(desk):
    async def body(world):
        results = await asyncio.gather(
            *(world.take(operator) for operator in (world.asha, world.ben) * 4), return_exceptions=True
        )
        chat = await world.chat()
        assert chat.owner in (world.asha, world.ben)
        refused = [result for result in results if result is not None]
        assert len(refused) == 4 and all(error.code == "owned_by_other" for error in refused)
        assert await world.events() == [("taken_over", chat.owner)]

    desk(body)


def test_replacing_an_owner_means_naming_them(desk):
    async def body(world):
        await world.take(world.asha)
        for named in (None, "Someone"):
            with pytest.raises(NotAllowed, match="owned_by_other"):
                await world.take(world.ben, from_owner=named)
        await world.take(world.ben, from_owner=world.asha)
        assert (await world.chat()).owner == world.ben
        with pytest.raises(NotAllowed, match="not_owner"):
            await world.write("Still me", world.asha)
        with pytest.raises(NotAllowed, match="owned_by_other"):
            await world.release("team", world.asha)

    desk(body)


def test_manual_messages_reach_the_customer_once(desk):
    async def body(world):
        client = world.as_("Asha")
        url = "/operations/conversations/NDR1"
        message = {"text": " Hello, how can I help? ", "client_id": str(uuid4())}
        reply = await client.post(f"{url}/messages", json=message)
        assert (reply.status_code, reply.json()["detail"]) == (409, "not_owner")
        assert (await client.post(f"{url}/take-over", json={})).json()["owner"] == "Asha"
        replies = await asyncio.gather(*(client.post(f"{url}/messages", json=message) for _ in range(5)))
        assert sorted(reply.status_code for reply in replies) in ([201] * 5, [201] * 4 + [409])
        [sent] = [m for m in await world.rows(Message) if m.sender == "operator"]
        assert sent.body == "Hello, how can I help?" and sent.operator == world.asha

        view = (await client.get("/chat", headers={"X-Chat-Token": (await world.chat()).token})).json()
        assert (
            view["status"] == "team" and view["choices"] == [] and view["messages"][-1]["body"] == sent.body
        )
        assert "Asha" not in str(view)  # the customer does not see who wrote it

    desk(body)


def test_stop_ends_manual_messages_too(desk):
    async def body(world):
        await world.take()
        await world.put("STOP")
        with pytest.raises(NotAllowed, match="opted_out"):  # saved, but not even processed yet
            await world.write("One more thing")
        await world.settle()
        assert len(await world.bot()) == 1  # a person has the chat, so no automatic confirmation either
        assert len(await world.rows(OptOut)) == 1 and world.fake.actions() == ["opt-out"]
        with pytest.raises(NotAllowed, match="opted_out"):
            await world.write("One more thing")
        with pytest.raises(NotAllowed, match="opted_out"):
            await world.release("assistant")
        await world.release("team")
        assert (await world.chat()).stage == "stopped"
        with pytest.raises(NotAllowed, match="opted_out"):
            await world.take()

    desk(body)


def test_release_returns_control_only_when_allowed(desk):
    async def body(world):
        with pytest.raises(NotAllowed, match="not_taken_over"):
            await world.release("assistant")
        await world.say("I want your manager")  # goes to the queue
        await world.take()
        with pytest.raises(NotAllowed, match="owned_by_other"):
            await world.release("assistant", world.ben)
        await world.release("team")
        assert await world.say("Please come tomorrow evening") == []  # the queue is not the assistant

        await world.take()
        said = len(await world.bot())
        await world.release("assistant")
        assert len(await world.bot()) == said  # it waits for the customer
        await world.say("Please come tomorrow evening", "yes")
        assert world.fake.actions() == ["reattempt"] and (await world.chat()).stage == "done"

    desk(body)


def test_a_yes_from_before_the_takeover_books_nothing_after_release(desk):
    async def body(world):
        await world.say("Please come tomorrow evening")
        await world.take()
        await world.release("assistant")
        assert (await world.chat()).draft == {}
        await world.say("yes")
        assert world.fake.applied == []

    desk(body)


def test_the_assistant_does_not_get_back_a_case_that_needs_a_person(desk):
    async def body(world):
        await world.say("Please come tomorrow evening", "yes", "come friday")
        assert (await world.case()).handoff_reason == "change_requested"
        await world.take()
        with pytest.raises(NotAllowed, match="needs_a_person"):
            await world.release("assistant")
        assert (await world.chat()).owner == world.asha

    desk(body)


def test_reminder_still_works_after_release(desk):
    async def body(world):
        await world.take()
        await world.release("assistant")
        async with world.sessions.begin() as session:
            await session.execute(update(Conversation).values(last_activity_at=world.now))
        world.now += timedelta(minutes=46)
        await world.agent.follow_up()
        assert (await world.bot())[-1].startswith("A quick reminder")
        world.now += timedelta(minutes=46)
        await world.agent.follow_up()
        assert (await world.case()).handoff_reason == "no_reply"
        assert (await world.chat()).stage == "team"

    desk(body)


def test_an_operator_settles_a_handed_over_case(desk):
    async def body(world):
        world.now = datetime.now(UTC)
        await world.say("I want your manager")
        client = world.as_("Asha")
        day, slots = available_slots(world.now)[-1]
        choice = {"type": "reschedule", "date": day.isoformat(), "slot": slots[-1].value}
        reply = await client.post("/cases/NDR1/resolution", json=choice)
        assert (reply.status_code, reply.json()["detail"]) == (409, "take_over_first")
        await client.post("/operations/conversations/NDR1/take-over", json={})
        replies = await asyncio.gather(
            *(client.post("/cases/NDR1/resolution", json=choice) for _ in range(5))
        )
        assert {reply.status_code for reply in replies} == {202}
        world.now = datetime.now(UTC)
        said = len(await world.bot())
        await world.settle()
        assert world.fake.actions() == ["reattempt"]  # booked once
        assert len(await world.bot()) == said
        view = (await client.get("/operations/conversations/NDR1")).json()
        assert view["case_status"] == "resolved" and view["status"] == "completed"
        assert [event["event"] for event in view["history"]] == [
            "handed_to_operations",
            "taken_over",
            "resolution_chosen",
            "tms_confirmed",
        ]
        assert view["history"][2]["operator"] == "Asha"
        [action] = view["actions"]
        assert action["status"] == "succeeded" and action["requested_at"] <= action["finished_at"]
        assert (await world.metrics()).resolved_with_person == 1

    desk(body)


def test_staff_cannot_settle_after_stop(desk):
    async def body(world):
        await world.say("I want your manager")
        await world.take()
        await world.stop()
        with pytest.raises(NotAllowed, match="opted_out"):
            await service.choose_resolution(
                world.sessions, world.tms, "t1", "NDR1", RESCHEDULE,
                actor="operator", operator=world.asha, now=world.now,
            )  # fmt: skip

    desk(body)


# Watching


def test_list_and_filters(desk):
    async def body(world):
        await world.store("NDR2", "DLV2", brand="boAt", customer={"name": "Bala", "phone": "8888877777"})
        await world.open("NDR2")
        world.now += timedelta(minutes=1)
        await world.say("I want your manager")
        client = world.as_("Asha")

        async def ids(**query):
            reply = (await client.get("/operations/conversations", params=query)).json()
            assert reply["waiting"] == 1 and reply["brands"] == ["Plum", "boAt"]
            return [item["ndr_id"] for item in reply["items"]], reply["total"]

        assert await ids() == (["NDR1", "NDR2"], 2)
        assert await ids(limit=1, offset=1) == (["NDR2"], 2)
        assert await ids(order="oldest") == (["NDR2", "NDR1"], 2)
        assert await ids(awb="dlv2") == (["NDR2"], 1)
        assert await ids(awb="%") == ([], 0)
        assert await ids(brand="boAt") == (["NDR2"], 1)
        assert await ids(agent="waiting") == (["NDR1"], 1)
        assert await ids(agent="assistant") == (["NDR2"], 1)
        await world.take()
        reply = (await client.get("/operations/conversations", params={"agent": "operator"})).json()
        assert reply["items"][0]["owner"] == "Asha" and reply["waiting"] == 0
        await world.stop("NDR2")
        reply = (await client.get("/operations/conversations", params={"status": "opted_out"})).json()
        assert [item["agent"] for item in reply["items"]] == ["off"]
        assert (await client.get("/operations/conversations?agent=x")).status_code == 422

    desk(body)


def test_detail_shows_what_was_understood_and_collected(desk):
    async def body(world):
        await world.say("Please come tomorrow evening")
        client = world.as_("Asha")
        view = (await client.get("/operations/conversations/NDR1")).json()
        assert view["intent"] == "choose_slot" and view["collected"]["slot"] == "evening"
        assert [message["sender"] for message in view["messages"]] == ["bot", "customer", "bot"]
        assert view["actions"] == [] and view["phone"] == PHONE and view["shipment"] is None
        live = (await client.post("/operations/conversations/NDR1/shipment")).json()
        assert live["status"] == "NDR"
        view = (await client.get("/operations/conversations/NDR1")).json()
        assert view["shipment"]["status"] == "NDR"
        world.fake.faults["DLV1"] = ["500"] * 5
        assert (await client.post("/operations/conversations/NDR1/shipment")).status_code == 503
        assert (await client.get("/operations/conversations/NOPE")).status_code == 404

    desk(body)


def test_the_timeline_holds_every_event_of_a_shipment(desk):
    async def body(world):
        client = world.as_("Asha")
        world.now += timedelta(minutes=46)
        await world.agent.follow_up()
        await world.say("Please come tomorrow evening", "yes")
        await world.take()
        await world.write("Hello, this is Asha.")
        assert (await client.post("/operations/conversations/NDR1/shipment")).status_code == 200

        reply = await client.get("/operations/shipments/DLV1/timeline")
        events = reply.json()
        assert events == sorted(events, key=lambda event: datetime.fromisoformat(event["at"]))
        seen = [(event["actor"], event["event"]) for event in events]
        for expected in (
            ("courier", "delivery_failed"),
            ("system", "ndr_received"),
            ("bot", "chat_opened"),
            ("bot", "reminder_sent"),
            ("customer", "message"),
            ("customer", "resolution_chosen"),
            ("system", "tms_requested"),
            ("system", "tms_confirmed"),
            ("operator", "taken_over"),
            ("operator", "message"),
            ("tms", "status_seen"),
        ):
            assert expected in seen, expected
        assert seen.index(("customer", "resolution_chosen")) < seen.index(("system", "tms_requested"))
        assert seen.count(("bot", "chat_opened")) == seen.count(("bot", "reminder_sent")) == 1
        assert PHONE not in reply.text and "this is Asha" not in reply.text  # no customer data, no texts

        assert (await client.get("/operations/shipments/NOPE/timeline")).status_code == 404
        main.app.state.tenant_id = "t2"
        assert (await client.get("/operations/shipments/DLV1/timeline")).status_code == 404

    desk(body)


def test_the_timeline_covers_every_failed_attempt(desk):
    async def body(world):
        await world.store("NDR2", attempt_no=2)
        await world.store("NDR3", awb="DLV3")  # another shipment, without a chat or a case
        await world.take()
        other = (await world.as_("Asha").get("/operations/shipments/DLV3/timeline")).json()
        assert [event["event"] for event in other] == ["delivery_failed", "ndr_received"]
        events = (await world.as_("Asha").get("/operations/shipments/DLV1/timeline")).json()
        failed = [event["ndr_id"] for event in events if event["event"] == "delivery_failed"]
        assert sorted(failed) == ["NDR1", "NDR2"]

    desk(body)


def test_another_tenants_chat_is_invisible(desk):
    async def body(world):
        client = world.as_("Asha")
        main.app.state.tenant_id = "t2"
        assert (await client.get("/operations/conversations")).json()["total"] == 0
        assert (await client.get("/operations/conversations/NDR1")).status_code == 404
        assert (await client.post("/operations/conversations/NDR1/take-over", json={})).status_code == 404

    desk(body)


# Numbers


async def _booked(world, choice=OTHER_SLOT):
    await world.choose(choice)
    await world.writer.run_due()


def test_a_booking_is_not_a_rescue(desk):
    async def body(world):
        await world.choose(OTHER_SLOT)
        assert (await world.metrics(["DELIVERED"])).booked == 0  # saved, but not confirmed by the TMS
        await world.writer.run_due()
        numbers = await world.metrics(["DELIVERED"])
        assert (numbers.booked, numbers.upcoming, numbers.delivered) == (1, 1, 0)
        assert numbers.success_rate is None and numbers.cost_per_rescue is None
        assert numbers.rescued_value == 0 and numbers.booked_value == 399
        world.now += timedelta(days=2)  # the slot has passed and nobody told us anything
        numbers = await world.metrics(["DELIVERED"])
        assert (numbers.upcoming, numbers.awaiting_result, numbers.delivered) == (0, 1, 0)

    desk(body)


def test_without_a_delivered_signal_nothing_is_claimed(desk):
    async def body(world):
        await _booked(world)
        numbers = await world.metrics()
        assert not numbers.delivery_signal
        for value in (numbers.delivered, numbers.success_rate, numbers.rto_rate, numbers.rescued_value):
            assert value is None
        assert numbers.cost_per_rescue is None and numbers.human_cost is None

    desk(body)


def test_only_the_tms_can_report_a_delivery(desk):
    async def body(world):
        await world.say("Can I pay by UPI?", "yes")
        tracker = OutcomeTracker(
            world.tms, world.sessions, "t1", frozenset({"DELIVERED"}), now=lambda: world.now
        )
        await tracker.check_due()
        assert await world.rows(ShipmentCheck) == []  # the slot is not over, so the TMS is left alone
        world.now += timedelta(days=2)
        world.fake.state["status"] = "SOMETHING_NEW"
        await tracker.check_due()
        numbers = await world.metrics(["DELIVERED"])
        assert numbers.unknown_statuses == ["SOMETHING_NEW"] and numbers.awaiting_result == 1

        world.fake.state["status"] = "DELIVERED"
        await tracker.check_due()
        assert (await world.rows(ShipmentCheck))[0].status == "SOMETHING_NEW"  # not more than once an hour
        world.now += timedelta(hours=1)
        await tracker.check_due()
        numbers = await world.metrics(["DELIVERED"], human=Decimal(20))
        assert (numbers.delivered, numbers.success_rate, numbers.rto_rate) == (1, 1.0, 0.0)
        assert numbers.rescued_value == 399 and numbers.resolved_by_assistant == 1
        assert numbers.human_cost == 0 and numbers.cost_per_rescue == numbers.ai_cost > 0

    desk(body)


def test_another_failed_attempt_is_a_failed_reattempt(desk):
    async def body(world):
        await _booked(world)
        await world.store("NDR2", "DLV1", attempted_at="2026-12-23T15:00:00+05:30", attempt_no=2)
        world.now += timedelta(days=1, hours=8)
        numbers = await world.metrics(["DELIVERED"])
        assert (numbers.failed, numbers.delivered, numbers.success_rate) == (1, 0, 0.0)
        assert (numbers.ndrs, numbers.shipments) == (2, 1)
        assert (await world.metrics()).success_rate is None  # only failures can be seen, so no rate

    desk(body)


def test_returns_come_from_the_tms(desk):
    async def body(world):
        await world.choose(RTO)
        assert (await world.metrics(["DELIVERED"])).returned == 0
        await world.writer.run_due()
        numbers = await world.metrics(["DELIVERED"])
        assert (numbers.returned, numbers.rto_rate, numbers.booked) == (1, 1.0, 0)

    desk(body)


@pytest.mark.parametrize(
    ("failed_again", "status", "hours", "outcome"),
    [
        (False, None, 0, "upcoming"),
        (False, "REATTEMPT_SCHEDULED", 100, "awaiting_result"),
        (False, "DELIVERED", 100, "delivered"),
        (True, "DELIVERED", 100, "failed"),
        (False, "RTO_CONFIRMED", 0, "failed"),
    ],
)
def test_booking_outcomes(failed_again, status, hours, outcome):
    now = datetime(2026, 12, 23, 9, tzinfo=IST) + timedelta(hours=hours)
    found = booking_outcome(
        {"date": TOMORROW, "slot": "morning"},
        failed_again=failed_again,
        status=status,
        delivered=frozenset({"DELIVERED"}),
        now=now,
    )
    assert found == outcome


def test_results_per_brand_add_up_to_the_totals(desk):
    async def body(world):
        await world.store("NDR2", "DLV2", brand="boAt")
        await world.store("NDR3", "DLV3", brand="boAt")
        await world.open("NDR2")
        await world.say("Please come tomorrow evening", "yes")  # NDR1, Plum
        async with world.sessions.begin() as session:  # returned outside this system
            seen = {"status": "RTO_CONFIRMED", "status_since": world.now, "checked_at": world.now}
            session.add(ShipmentCheck(tenant_id="t1", awb="DLV2", events=[], **seen))
        numbers = await world.metrics()
        boat, plum = sorted(numbers.brands, key=lambda row: row.brand.lower())
        assert (boat.brand, boat.ndrs, boat.conversations, boat.replied) == ("boAt", 2, 1, 0)
        assert (boat.booked, boat.returned, boat.delivered) == (0, 1, None)
        assert (plum.ndrs, plum.replied, plum.booked, plum.returned) == (1, 1, 1, 0)
        for name in ("ndrs", "conversations", "replied", "booked", "failed", "returned"):
            assert sum(getattr(row, name) for row in numbers.brands) == getattr(numbers, name), name

    desk(body)


def test_response_and_handling_numbers(desk):
    async def body(world):
        assert (await world.metrics()).response_rate == 0
        await world.store("NDR2", "DLV2")
        await world.open("NDR2")
        world.now += timedelta(minutes=4)
        await world.say("Please come tomorrow evening")
        await world.take()
        numbers = await world.metrics(human=Decimal("12.50"))
        assert numbers.response_rate == 0.5 and numbers.average_minutes_to_reply == 4
        assert (numbers.human_chats, numbers.human_cost, numbers.ai_calls) == (1, 12.5, 1)
        assert numbers.contacted_in_30_min == 0

    desk(body)
