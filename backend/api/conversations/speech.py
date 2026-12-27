"""Voice in the customer chat.

Text to speech never gets an address, a pincode or a payment link: those are replaced before the text
is sent. Speech to text is different: a recording cannot be cleaned first, so the page warns before
every recording, and there is no microphone while we ask for an address. This is an exception for the
demo, decided by the user on 2026-12-27. For real customers the model has to run on our own servers.
"""

import re
from collections import OrderedDict
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import cast

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from api.cases.service import is_opted_out
from api.conversations import wording
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.routes import Token, find_chat
from core.deps import Session, TenantId, get_sessions
from integrations.ai.speech import HEAR_MODEL, SPEAK_MODEL, Speech, SpeechFailed

router = APIRouter(tags=["conversations"])

KINDS = ("audio/webm", "audio/mp4", "audio/ogg", "audio/mpeg", "audio/wav")
MAX_BYTES = 1_000_000  # 30 seconds, the most that Sarvam takes, is well below this
MAX_CALLS = 100  # per conversation, so one chat cannot run up a bill
NO_VOICE = ("address", "pincode")  # stages where the answer is an address
REMEMBER = 300  # recordings of replies. Most are fixed sentences.

PRIVATE = ("address", "current", "pincode", "link")
INSTEAD = {
    "en": "shown on your screen",
    "hi": "आपकी स्क्रीन पर देखें",
    "hinglish": "aapki screen par dekhein",
    "ta": "உங்கள் திரையில் பார்க்கவும்",
}


class Heard(BaseModel):
    text: str = Field(repr=False)


def _template(text: str) -> re.Pattern[str]:
    parts = re.split(r"\{(\w+)\}", text)
    return re.compile(
        "".join(f"(?P<{part}>.+)" if index % 2 else re.escape(part) for index, part in enumerate(parts)),
        re.DOTALL,
    )


# The sentences that hold something private. They are ours, so what is private in them is known.
_WITH_PRIVATE = [
    (language, _template(text))
    for texts in wording.TEXT.values()
    for language, text in texts.items()
    if any(f"{{{name}}}" in text for name in PRIVATE)
]


def speakable(text: str, language: str) -> str:
    """The reply without the address, the pincode or the link.

    Other replies cannot hold one: they are fixed, or come from an AI that never saw any.
    """
    for written_in, template in _WITH_PRIVATE:
        if found := template.fullmatch(text):
            for name in PRIVATE:
                if name in template.groupindex:
                    text = text.replace(found[name], INSTEAD[written_in])
            break
    return re.sub(r"https?://\S+|\d{5,}", INSTEAD[language], text)


@router.post("/chat/voice")
async def hear(request: Request, token: Token, session: Session, tenant_id: TenantId) -> Heard:
    """Turn a recording into text. The customer reads it and sends it like any other message."""
    speech = _speech(request)
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in KINDS:
        raise HTTPException(415, "unknown_audio")
    chat, ndr = await find_chat(session, tenant_id, token)
    if chat.stage == "stopped" or await is_opted_out(session, tenant_id, ndr.phone):
        raise HTTPException(409, "ended")
    if chat.stage in NO_VOICE:
        raise HTTPException(409, "write_the_address")
    await _check_limit(session, chat)
    chat_id, language = chat.id, chat.language
    audio = await _read(request.stream())
    await session.rollback()  # do not hold a connection while Sarvam works
    try:
        text, cost = await speech.hear(audio, kind, language)
    except SpeechFailed:
        raise HTTPException(503, "voice_unavailable") from None
    await _record(request, chat_id, HEAR_MODEL, cost)
    return Heard(text=text[:1000])


@router.get("/chat/speech/{message_id}")
async def speak(
    message_id: int, request: Request, token: Token, session: Session, tenant_id: TenantId
) -> Response:
    """One of the assistant's own replies as audio. What people write is not read out: it can hold anything."""
    speech = _speech(request)
    chat, _ = await find_chat(session, tenant_id, token)
    message = await session.get(Message, message_id)
    if message is None or message.conversation_id != chat.id or message.sender != "bot":
        raise HTTPException(404, "unknown_message")
    chat_id, language = chat.id, chat.language
    text = speakable(message.body, language)
    remembered = cast(OrderedDict[tuple[str, str], bytes], request.app.state.spoken)
    audio = remembered.get((language, text))
    if audio is None:
        await _check_limit(session, chat)
        await session.rollback()
        try:
            audio, cost = await speech.speak(text, language)
        except SpeechFailed:
            raise HTTPException(503, "voice_unavailable") from None
        await _record(request, chat_id, SPEAK_MODEL, cost)
        remembered[(language, text)] = audio
        if len(remembered) > REMEMBER:
            remembered.popitem(last=False)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, no-store"})


def _speech(request: Request) -> Speech:
    speech = cast(Speech | None, getattr(request.app.state, "speech", None))
    if speech is None:
        raise HTTPException(503, "voice_unavailable")
    return speech


async def _read(stream: AsyncIterator[bytes]) -> bytes:
    audio = bytearray()
    async for chunk in stream:
        audio += chunk
        if len(audio) > MAX_BYTES:
            raise HTTPException(413, "recording_too_long")
    if not audio:
        raise HTTPException(422, "no_recording")
    return bytes(audio)


async def _check_limit(session: Session, chat: Conversation) -> None:
    calls = await session.scalar(
        select(func.count())
        .select_from(LLMCall)
        .where(LLMCall.conversation_id == chat.id, LLMCall.model.in_((HEAR_MODEL, SPEAK_MODEL)))
    )
    if (calls or 0) >= MAX_CALLS:
        raise HTTPException(429, "too_many_recordings")


async def _record(request: Request, conversation_id: int, model: str, cost: Decimal) -> None:
    async with get_sessions(request).begin() as session:
        session.add(
            LLMCall(
                conversation_id=conversation_id,
                model=model,
                ok=True,
                input_tokens=0,
                output_tokens=0,
                cost_inr=cost,
                milliseconds=0,
            )
        )
