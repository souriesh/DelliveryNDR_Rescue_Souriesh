"""Voice in the chat. Sarvam is faked, the rest is real."""

import base64
import json

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import update

from api.conversations import speech as voice
from api.conversations import wording
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.routes import router as chat_router
from api.conversations.speech import router, speakable
from integrations.ai.speech import Speech
from tests.test_conversations import FORM, chatting, press

WEBM = {"Content-Type": "audio/webm;codecs=opus"}


class FakeSarvam:
    def __init__(self):
        self.requests = []
        self.statuses = []

    def __call__(self, request):
        self.requests.append(request)
        if status := self.statuses.pop(0) if self.statuses else None:
            return httpx.Response(status, json={"error": {}})
        if request.url.path == "/speech-to-text":
            return httpx.Response(200, json={"transcript": " kal  shaam ", "segments": [{"end": 30}]})
        return httpx.Response(200, json={"audios": [base64.b64encode(b"mp3").decode()]})

    def spoken(self):
        return [json.loads(r.content)["text"] for r in self.requests if r.url.path == "/text-to-speech"]


def speaking(body, *, key=True):
    async def run(world):
        world.sarvam_speech = FakeSarvam()
        app = FastAPI()
        app.include_router(chat_router)
        app.include_router(router)
        app.state.sessions, app.state.tenant_id, app.state.agent = world.sessions, "t1", world.agent
        app.state.spoken = voice.OrderedDict()
        app.state.speech = (
            Speech(SecretStr("k"), transport=httpx.MockTransport(world.sarvam_speech)) if key else None
        )
        headers = {"X-Chat-Token": (await world.chat()).token}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://chat", headers=headers
        ) as http:
            await body(world, http)

    chatting(run)


async def last_reply(world):
    return [message for message in await world.rows(Message) if message.sender == "bot"][-1]


@pytest.mark.parametrize(
    ("language", "code", "mode"), [("hinglish", b"hi-IN", b"translit"), ("ta", b"ta-IN", b"transcribe")]
)
def test_a_recording_becomes_text_that_is_not_sent_yet(language, code, mode):
    async def body(world, http):
        async with world.sessions.begin() as session:
            await session.execute(update(Conversation).values(language=language))
        before = len(await world.rows(Message))
        response = await http.post("/chat/voice", content=b"sound", headers=WEBM)
        assert response.json() == {"text": "kal shaam"}
        [request] = world.sarvam_speech.requests
        assert code in request.content and mode in request.content and b"saaras:v4" in request.content
        assert len(await world.rows(Message)) == before
        [call] = await world.rows(LLMCall)
        assert float(call.cost_inr) == pytest.approx(0.245)

    speaking(body)


def test_no_recording_is_taken_while_we_ask_for_an_address():
    async def body(world, http):
        assert (await http.get("/chat")).json()["voice"]
        for words in (press("correct_address"), "change my pincode to 400001"):
            await world.say(words)
            assert not (await http.get("/chat")).json()["voice"]
            response = await http.post("/chat/voice", content=b"sound", headers=WEBM)
            assert (response.status_code, response.json()["detail"]) == (409, "write_the_address")
            await world.say(press("keep_address"))
        assert world.sarvam_speech.requests == []

    speaking(body)


def test_refused_recordings_never_reach_sarvam():
    async def body(world, http):
        async def post(content=b"sound", **headers):
            return (await http.post("/chat/voice", content=content, headers=WEBM | headers)).status_code

        assert await post(**{"Content-Type": "text/plain"}) == 415
        assert await post(b"") == 422
        assert await post(b"x" * (voice.MAX_BYTES + 1)) == 413
        assert await post(**{"X-Chat-Token": "wrong"}) == 404
        await world.say("STOP")
        assert await post() == 409
        assert world.sarvam_speech.requests == []

    speaking(body)


def test_replies_are_read_out_once_and_without_the_address():
    async def body(world, http):
        await world.say(FORM)
        reply = await last_reply(world)
        assert "Flat 302" in reply.body
        for _ in range(2):
            response = await http.get(f"/chat/speech/{reply.id}")
            assert response.content == b"mp3" and response.headers["content-type"] == "audio/mpeg"
        [spoken] = world.sarvam_speech.spoken()  # the second time from memory
        assert "shown on your screen" in spoken and "December" in spoken
        assert not any(private in spoken for private in ("302", "Shanti", "SBI", "400021"))

    speaking(body)


def test_only_the_assistants_replies_in_this_chat_are_read_out():
    async def body(world, http):
        await world.say("hello")
        async with world.sessions.begin() as session:
            session.add(Message(conversation_id=1, sender="operator", body="x", handled=True, at=world.now))
        for message in await world.rows(Message):
            status = (await http.get(f"/chat/speech/{message.id}")).status_code
            assert status == (200 if message.sender == "bot" else 404)
        assert (await http.get("/chat/speech/999")).status_code == 404

    speaking(body)


def test_a_failing_sarvam_is_tried_twice_and_then_reported():
    async def body(world, http):
        world.sarvam_speech.statuses = [500]
        assert (await http.post("/chat/voice", content=b"sound", headers=WEBM)).status_code == 200
        world.sarvam_speech.statuses = [402]
        assert (await http.post("/chat/voice", content=b"sound", headers=WEBM)).status_code == 503
        assert len(world.sarvam_speech.requests) == 3

    speaking(body)


def test_one_chat_cannot_run_up_a_bill(monkeypatch):
    monkeypatch.setattr(voice, "MAX_CALLS", 1)

    async def body(world, http):
        assert (await http.post("/chat/voice", content=b"sound", headers=WEBM)).status_code == 200
        assert (await http.post("/chat/voice", content=b"sound", headers=WEBM)).status_code == 429

    speaking(body)


def test_without_a_key_there_is_no_voice():
    async def body(world, http):
        assert (await http.post("/chat/voice", content=b"sound", headers=WEBM)).status_code == 503

    speaking(body, key=False)


@pytest.mark.parametrize("language", wording.LANGUAGES)
def test_no_sentence_reads_out_something_private(language):
    private = {
        "address": "Flat 302, Shanti, SBI ATM, Mumbai, 400021",
        "current": "1 Secret Street, Mumbai, 400021",
        "pincode": "560100",
        "link": "https://pay.test/SECRET",
    }
    others = dict.fromkeys(
        (
            "brand",
            "when",
            "day",
            "days",
            "missing",
            "items",
            "amount",
            "tried",
            "reason",
            "hello",
            "languages",
        ),
        "word",
    )
    for texts in wording.TEXT.values():
        spoken = speakable(texts[language].format(**private, **others), language)
        assert not any(
            part in spoken for part in ("302", "Shanti", "Secret", "SBI", "4000", "5601", "SECRET")
        )
