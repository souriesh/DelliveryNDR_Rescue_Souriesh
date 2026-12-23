"""What endpoints need from the running app."""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import Sessions


def get_sessions(request: Request) -> Sessions:
    return cast(Sessions, request.app.state.sessions)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_sessions(request)() as session:
        yield session


def get_tenant_id(request: Request) -> str:
    return cast(str, request.app.state.tenant_id)


Session = Annotated[AsyncSession, Depends(get_session)]
TenantId = Annotated[str, Depends(get_tenant_id)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
