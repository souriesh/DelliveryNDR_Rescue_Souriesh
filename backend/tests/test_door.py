"""Which web pages may call the real app from a browser."""

import httpx

import main
from tests.database import with_database
from tests.test_operations import Desk

SITE = "https://console.test"


def test_only_our_site_may_call_from_a_browser():
    async def body(sessions):
        await Desk(sessions).set_up()
        ask = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-operator"}
        main.app.state.frontend_origins = frozenset({SITE})
        transport = httpx.ASGITransport(app=main.app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="https://api.test") as client:
                for origin, allowed in ((SITE, SITE), ("https://evil.test", None), ("null", None)):
                    page = {"Origin": origin, "Sec-Fetch-Site": "cross-site"}
                    for reply in (
                        await client.options("/cases/NDR1/opt-out", headers=page | ask),
                        await client.get("/cases", headers=page),
                    ):
                        assert reply.headers.get("access-control-allow-origin") == allowed
                    reply = await client.post("/cases/NDR1/opt-out", headers=page)
                    assert reply.status_code == (202 if allowed else 403)
        finally:
            main.app.state.frontend_origins = frozenset()

    with_database(body)
