"""Which web pages may call the backend from a browser. The console and the chat page are plain files on
another address, so the browser asks us first.

This is not a login: there is none, so anyone who knows the address can call the backend directly.
"""

from collections.abc import MutableMapping
from typing import Any

from fastapi import Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


class Door:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin", "")
        known = origin in getattr(scope["app"].state, "frontend_origins", frozenset())

        async def answer(message: MutableMapping[str, Any]) -> None:
            if known and message["type"] == "http.response.start":
                added = MutableHeaders(scope=message)
                added["Access-Control-Allow-Origin"] = origin
                added.append("Vary", "Origin")
            await send(message)

        if scope["method"] == "OPTIONS" and "access-control-request-method" in headers:
            allowed = {
                "Access-Control-Allow-Methods": "GET, POST, PUT",
                "Access-Control-Allow-Headers": "Content-Type, X-Chat-Token, X-Operator",
                "Access-Control-Max-Age": "7200",
            }
            await Response(status_code=204, headers=allowed if known else {})(scope, receive, answer)
            return
        await self._app(scope, receive, answer)


def is_our_page(request: Request) -> bool:
    return request.headers.get("origin", "") in getattr(request.app.state, "frontend_origins", frozenset())
