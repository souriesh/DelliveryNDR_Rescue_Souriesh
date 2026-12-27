"""The two test hooks that the client's automated tests call. Their paths and fields are fixed.

They answer 404 unless EVAL_ENDPOINTS is on.
"""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from api.conversations.agent import CannotOpen
from api.conversations.schemas import NoNull
from api.evaluation.service import CannotStart, Evaluations
from integrations.tms.client import TMSAuthError, TMSError

router = APIRouter(prefix="/api/eval/conversations", include_in_schema=False)


class Start(BaseModel):
    awb: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    tms_api_key: SecretStr


class CustomerText(BaseModel):
    text: Annotated[str, NoNull] = Field(repr=False)


class Reply(BaseModel):
    text: str


class Replies(BaseModel):
    messages: list[Reply]


class Started(Replies):
    conversation_id: str


def get_evaluations(request: Request) -> Evaluations:
    found = getattr(request.app.state, "evaluations", None)
    if found is None:
        raise HTTPException(404)
    return cast(Evaluations, found)


Tests = Annotated[Evaluations, Depends(get_evaluations)]


@router.post("")
async def start(body: Start, tests: Tests) -> Started:
    """Start the conversation for the NDR of a shipment, read from the TMS with the given key."""
    key = body.tms_api_key.get_secret_value()
    if not key or not all("!" <= char <= "~" for char in key):  # cannot be sent in a header
        raise HTTPException(401, "bad_tms_api_key")
    try:
        token, texts = await tests.start(body.awb, body.tms_api_key)
    except CannotStart as exc:
        raise HTTPException(exc.status, exc.code) from None
    except CannotOpen as exc:
        raise HTTPException(409, str(exc)) from None
    except TMSAuthError:
        raise HTTPException(401, "bad_tms_api_key") from None
    except TMSError:
        raise HTTPException(503, "tms_unavailable") from None
    return Started(conversation_id=token, messages=[Reply(text=text) for text in texts])


@router.post("/{conversation_id}/messages")
async def send(conversation_id: str, body: CustomerText, tests: Tests) -> Replies:
    """Deliver one customer message. Answers once everything it led to is done, TMS writes included."""
    try:
        texts = await tests.deliver(conversation_id, body.text)
    except CannotStart as exc:
        raise HTTPException(exc.status, exc.code) from None
    return Replies(messages=[Reply(text=text) for text in texts])
