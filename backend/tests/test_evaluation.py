"""The test hooks, against a fake TMS that loses answers. They must behave as the client described them."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from api.cases.models import TMSOperation
from api.cases.rules import IST, available_slots
from api.conversations.models import Conversation, Message
from api.evaluation import service
from api.evaluation.routes import router
from api.evaluation.service import Evaluations
from api.operations.metrics import load_metrics
from integrations.ai.sarvam import SarvamClient
from integrations.tms.models import Slot
from tests.database import with_database
from tests.fakes import FakeTime, FakeTMS, make_client, reply
from tests.test_conversations import FakeAI

KEY = "their-secret-key"
PATH = "/api/eval/conversations"


def next_day():
    """The first day from tomorrow that has every slot, whatever the date is when this runs."""
    now = datetime.now(UTC)
    tomorrow = now.astimezone(IST).date() + timedelta(days=1)
    return next(day for day, _ in available_slots(now) if day >= tomorrow)


class Shipment(FakeTMS):
    """Also answers the lookup by AWB."""

    def __init__(self, awb="DLV1", language="en", **changes):
        super().__init__(awb)
        self.ndrs = [
            {
                "ndr_id": f"NDR-{awb}",
                "awb": awb,
                "status": "open",
                "brand": "Plum",
                "reason_code": "ADDRESS_ISSUE",
                "attempt_no": 1,
                "attempted_at": "2026-12-01T05:00:00Z",  # old ones count too
                "payment_mode": "COD",
                "cod_amount": 399,
                "customer": {"name": "Asha Test", "phone": "9999988888", "preferred_language": language},
                "address": {"line1": "1 Secret Street", "city": "Mumbai", "pincode": "400021"},
                "items": [],
            }
            | changes
        ]

    def __call__(self, request):
        if request.url.path != "/v1/ndr":
            return super().__call__(request)
        if self.faults.get("ndr"):
            return httpx.Response(self.faults["ndr"].pop(0), json={"error": {"code": "NO"}})
        found = [ndr for ndr in self.ndrs if ndr["awb"] == request.url.params["awb"]]
        return reply(found, page=1, total=len(found), next_page=None)


class Suite:
    def __init__(self, sessions, tms):
        self.sessions, self.tms, self.keys = sessions, tms, []
        ai = FakeAI()
        day = next_day().strftime("%A").lower()
        ai.knows = {"book it": {"intent": "choose_slot", "day": day, "slot": "evening"}} | ai.knows
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.state.evaluations = Evaluations(
            "https://tms.test",
            sessions,
            SarvamClient(SecretStr("ai-key"), transport=httpx.MockTransport(ai)),
            connect=self.connect,
        )
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")

    def connect(self, base_url, key):
        self.keys.append(key.get_secret_value())
        return make_client(self.tms, FakeTime())

    async def start(self, awb="DLV1", key=KEY):
        return await self.http.post(PATH, json={"awb": awb, "tms_api_key": key})

    async def open(self):
        answer = await self.start()
        assert answer.status_code == 200, answer.text
        return answer.json()["conversation_id"]

    async def say(self, chat, text):
        answer = await self.http.post(f"{PATH}/{chat}/messages", json={"text": text})
        assert answer.status_code == 200, answer.text
        assert set(answer.json()) == {"messages"}
        return [message["text"] for message in answer.json()["messages"]]


def hooked(body, tms=None):
    async def run(sessions):
        tests = Suite(sessions, tms or Shipment())
        evaluations = tests.app.state.evaluations
        try:
            await body(tests)
        finally:
            await evaluations.aclose()

    with_database(run)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(service, "RETRY", 0.05)
    monkeypatch.setattr(service, "LOOK_AGAIN", 0.02)


def test_a_booking_is_in_the_tms_before_the_reply_returns():
    async def body(tests):
        started = (await tests.start()).json()
        assert set(started) == {"conversation_id", "messages"}
        assert started["messages"][0]["text"].startswith("Hello from Dellivery")
        chat = started["conversation_id"]
        [question] = await tests.say(chat, "please book it")
        assert question.endswith("Is that correct?") and tests.tms.applied == []
        replies = await tests.say(chat, "yes")
        assert replies[-1].startswith("Confirmed.")
        booked = {"date": next_day().isoformat(), "slot": Slot.EVENING.value}
        assert tests.tms.state["next_attempt"] == booked
        assert tests.tms.actions() == ["reattempt"]
        assert tests.keys == [KEY]

    hooked(body)


@pytest.mark.parametrize("losses", [1, 5, 7])
@pytest.mark.parametrize(
    ("words", "actions"),
    [
        (["please book it", "yes"], ["reattempt"]),
        (["can I pay by UPI", "yes"], ["payment-mode", "reattempt"]),
        (["Flat 302, Shanti Apartments, near SBI ATM, 400021", "yes"], ["address", "reattempt"]),
        (["I don't want it", "yes"], ["rto"]),
        (["STOP"], ["opt-out"]),
    ],
)
def test_lost_answers_never_repeat_a_write(words, actions, losses):
    """5 losses use up every quick retry, so the shipment is read again and the write recognised."""

    async def body(tests):
        chat = await tests.open()
        tests.tms.faults = {action: ["lost"] * losses for action in actions}
        for text in words:
            replies = await tests.say(chat, text)
        assert tests.tms.actions() == actions
        for action in actions:
            assert len({key for name, key in tests.tms.calls if name == action}) == 1
        assert replies[-1].startswith(("Confirmed.", "Please pay here", "Done."))

    hooked(body)


def test_tms_errors_and_a_failing_lookup_are_waited_for():
    async def body(tests):
        tests.tms.faults = {"ndr": [500, 500], "reattempt": ["500"] * 6, "DLV1": ["500"] * 6}
        chat = await tests.open()
        await tests.say(chat, "please book it")
        assert (await tests.say(chat, "yes"))[-1].startswith("Confirmed.")
        assert tests.tms.actions() == ["reattempt"]

    hooked(body)


@pytest.mark.parametrize(
    ("language", "word"), [("hi", "नमस्ते"), ("hinglish", "Namaste"), ("ta", "வணக்கம்"), (None, "Hello")]
)
def test_opens_in_the_language_of_the_ndr(language, word):
    async def body(tests):
        assert (await tests.start()).json()["messages"][0]["text"].startswith(word)

    hooked(body, Shipment(language=language))


def test_stop_is_answered_once_and_then_silence():
    async def body(tests):
        chat = await tests.open()
        assert await tests.say(chat, "STOP") == ["Done. We will not message you again."]
        assert tests.tms.state["opted_out"]
        assert await tests.say(chat, "please book it") == []
        assert await tests.say(chat, "STOP") == []
        assert tests.tms.actions() == ["opt-out"]

    hooked(body)


def test_starting_again_continues_the_same_chat_and_cannot_book_twice():
    async def body(tests):
        chat = await tests.open()
        await tests.say(chat, "please book it")
        again = (await tests.start()).json()
        assert again["conversation_id"] == chat
        assert again["messages"][0]["text"].endswith("Is that correct?")
        both = await asyncio.gather(tests.say(chat, "yes"), tests.say(chat, "yes"))
        assert all(replies[-1].startswith("Confirmed.") for replies in both)
        assert tests.tms.actions() == ["reattempt"]

    hooked(body)


def test_a_slow_tms_returns_what_was_said_and_the_booking_still_finishes(monkeypatch):
    monkeypatch.setattr(service, "ANSWER_WITHIN", 3.0)

    async def body(tests):
        chat = await tests.open()
        await tests.say(chat, "please book it")
        tests.tms.faults = {"DLV1": ["500"] * 38}
        assert (await tests.say(chat, "yes"))[-1].startswith("Thank you. We are sending")
        async with asyncio.timeout(20):
            while tests.tms.actions() != ["reattempt"]:
                await asyncio.sleep(0.05)

    hooked(body)


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"awb": "OTHER"}, 404, "unknown_awb"),
        ({"status": "closed"}, 409, "ndr_closed"),
        ({"customer": {"name": "A", "phone": "12"}}, 422, "ndr_not_usable"),
    ],
)
def test_shipments_that_cannot_be_started(change, status, code):
    async def body(tests):
        answer = await tests.start()
        assert (answer.status_code, answer.json()["detail"]) == (status, code)

    hooked(body, Shipment(**change))


def test_bad_keys_bad_input_and_restarts():
    async def body(tests):
        tests.tms.faults = {"ndr": [401]}
        assert (await tests.start()).status_code == 401
        assert (await tests.start(key="has space")).status_code == 401
        assert (await tests.start(key="")).status_code == 401
        assert (await tests.start(awb="../x")).status_code == 422
        assert (await tests.http.post(f"{PATH}/nope/messages", json={"text": "hi"})).status_code == 404
        chat = await tests.open()
        assert (await tests.http.post(f"{PATH}/{chat}/messages", json={"text": " "})).status_code == 422
        tests.app.state.evaluations._testers.clear()  # as after a restart: the key is gone
        lost = await tests.http.post(f"{PATH}/{chat}/messages", json={"text": "hi"})
        assert (lost.status_code, lost.json()["detail"]) == (409, "start_again")
        assert await tests.open() == chat

        tests.app.state.evaluations = None  # EVAL_ENDPOINTS is off
        assert (await tests.start()).status_code == 404
        assert (await tests.http.post(f"{PATH}/{chat}/messages", json={"text": "hi"})).status_code == 404

    hooked(body)


def test_nothing_reaches_the_console_and_the_key_is_not_kept(caplog):
    caplog.set_level(logging.DEBUG)

    async def body(tests):
        chat = await tests.open()
        await tests.say(chat, "please book it")
        await tests.say(chat, "yes")
        await tests.start(key="another-key")
        async with tests.sessions() as session:
            tenants = set(await session.scalars(select(Conversation.tenant_id)))
            assert len(tenants) == 2 and all(name.startswith("eval-") for name in tenants)
            kept = f"{tenants} {[vars(row) for row in await session.scalars(select(TMSOperation))]}"
            assert KEY not in kept
            assert await session.scalar(select(Message.id).limit(1))
            metrics = await load_metrics(
                session, "t1", datetime.now(UTC), delivered=frozenset(), human_cost_per_chat=None, waiting=0
            )
            assert (metrics.ndrs, metrics.conversations, metrics.booked, metrics.ai_calls) == (0, 0, 0, 0)

    hooked(body)
    for private in (KEY, "9999988888", "Secret Street"):
        assert private not in caplog.text
