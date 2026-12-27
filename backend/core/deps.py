"""What endpoints need from the running app."""

from collections.abc import AsyncIterator
from typing import Annotated, cast
from urllib.parse import unquote

from fastapi import Depends, Header, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import Sessions
from core.door import is_our_page


def get_sessions(request: Request) -> Sessions:
    return cast(Sessions, request.app.state.sessions)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_sessions(request)() as session:
        yield session


def get_tenant_id(request: Request) -> str:
    return cast(str, request.app.state.tenant_id)


def same_origin(request: Request) -> None:
    """Refuse changes that another website starts in the browser of someone using the console."""
    if (
        request.method not in ("GET", "HEAD")
        and request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")
        and not is_our_page(request)
    ):
        raise HTTPException(403, "cross_site_request")


def get_operator(
    x_operator: Annotated[str, Header(max_length=1000, description="URL-encoded name")] = "",
) -> str:
    """The name someone typed in the console, or "". It is a label and proves nothing: there is no login."""
    name = " ".join(unquote(x_operator).replace("\x00", "").split())
    if len(name) > 100:
        raise HTTPException(422, "name_too_long")
    return name


def get_named_operator(operator: Annotated[str, Depends(get_operator)]) -> str:
    if not operator:
        raise HTTPException(409, "name_needed")
    return operator


OperatorName = Annotated[str, Depends(get_operator)]
NamedOperator = Annotated[str, Depends(get_named_operator)]
Session = Annotated[AsyncSession, Depends(get_session)]
TenantId = Annotated[str, Depends(get_tenant_id)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
