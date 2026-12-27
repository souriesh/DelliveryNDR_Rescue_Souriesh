"""Speech with Sarvam: a recording to text, and a reply to audio.

A recording cannot be cleaned before it is sent, unlike text. See api/conversations/speech.py.
Never log what was said.
"""

import asyncio
import base64
import json
import logging
from decimal import Decimal
from typing import Any

import httpx
from pydantic import SecretStr

log = logging.getLogger(__name__)

HEAR_URL = "https://api.sarvam.ai/speech-to-text"
SPEAK_URL = "https://api.sarvam.ai/text-to-speech"
HEAR_MODEL = "saaras:v4"
SPEAK_MODEL = "bulbul:v4-flash"
# Pay as you go, in rupees: https://docs.sarvam.ai/api/getting-started/pricing.md
HEAR_PRICE = Decimal("0.49") / 60  # per second
SPEAK_PRICE = Decimal(2) / 1000  # per character
ATTEMPTS = 2

# Chat language: what is spoken, and how to write it down. English is left open, because customers
# often answer an English message in their own language. "translit" writes Hindi in Roman letters.
HEARD_AS = {
    "en": ("unknown", "transcribe"),
    "hi": ("hi-IN", "transcribe"),
    "hinglish": ("hi-IN", "translit"),
    "ta": ("ta-IN", "transcribe"),
}
VOICES = {
    "en": ("en-IN", "ishita_en_customer"),
    "hi": ("hi-IN", "ritu_hi_customer"),
    "hinglish": ("hi-IN", "simran_enhi_customer"),
    "ta": ("ta-IN", "nila_ta_customer"),
}


class SpeechFailed(Exception):
    """Sarvam did not give a usable answer. Holds nothing that was said."""


class Speech:
    def __init__(self, api_key: SecretStr, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            headers={"api-subscription-key": api_key.get_secret_value()},
            timeout=httpx.Timeout(20.0, connect=5.0),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def hear(self, audio: bytes, kind: str, language: str) -> tuple[str, Decimal]:
        """The text of a recording of up to 30 seconds, and what it cost. The text is "" for silence."""
        code, mode = HEARD_AS[language]
        body = await self._post(
            HEAR_URL,
            files={"file": (f"voice.{kind.split('/')[1]}", audio, kind)},
            data={
                "model": HEAR_MODEL,
                "mode": mode,
                "language_code": code,
                "timestamp_granularity": "segment",
            },
        )
        text = body.get("transcript")
        if not isinstance(text, str):
            raise SpeechFailed("unusable answer")
        try:
            seconds = Decimal(str(body["segments"][-1]["end"]))
        except (KeyError, IndexError, TypeError, ArithmeticError):
            seconds = Decimal(0)
        return " ".join(text.split()), seconds * HEAR_PRICE

    async def speak(self, text: str, language: str) -> tuple[bytes, Decimal]:
        """An MP3 of the text, and what it cost."""
        code, voice = VOICES[language]
        body = await self._post(
            SPEAK_URL,
            json={
                "model": SPEAK_MODEL,
                "text": text,
                "language_code": code,
                "speaker": voice,
                "output_audio_codec": "mp3",
            },
        )
        try:
            audio = base64.b64decode("".join(body["audios"]), validate=True)
        except (KeyError, TypeError, ValueError):
            audio = b""
        if not audio:
            raise SpeechFailed("unusable answer")
        return audio, len(text) * SPEAK_PRICE

    async def _post(self, url: str, **content: Any) -> dict[str, Any]:
        problem = ""
        for attempt in range(1, ATTEMPTS + 1):
            retry = False
            try:
                response = await self._http.post(url, **content)
            except httpx.RequestError as exc:
                problem, retry = type(exc).__name__, True
            else:
                if response.status_code == 200:
                    try:
                        body = response.json()
                    except json.JSONDecodeError:
                        body = None
                    if isinstance(body, dict):
                        return body
                    problem = "unusable answer"
                else:
                    problem = str(response.status_code)  # 402 means no credit, 403 a wrong key
                    retry = response.status_code == 429 or response.status_code >= 500
            log.warning("Speech call failed (%s), attempt %d/%d", problem, attempt, ATTEMPTS)
            if not retry:
                break
            if attempt < ATTEMPTS:
                await asyncio.sleep(1)
        raise SpeechFailed(problem)
