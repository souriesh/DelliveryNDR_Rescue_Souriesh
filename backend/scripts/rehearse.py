"""Follow one new NDR through the running system: created, contacted, answered, booked in the TMS.

Run from backend/. It creates one test NDR in the TMS sandbox and books its redelivery:
    uv run python -m scripts.rehearse https://backend-address

Uses only what a browser and the TMS see. Prints no customer details.
"""

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

import httpx

from api.cases.rules import IST
from core.config import Settings
from integrations.tms.client import TMSClient, TMSError


async def until[T](what: str, check: Callable[[], Awaitable[T | None]], seconds: float) -> T:
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        if (found := await check()) is not None:
            print(f"ok   {what} ({time.monotonic() - started:.0f}s)")
            return found
        await asyncio.sleep(2)
    sys.exit(f"FAIL {what}: not within {seconds:.0f}s")


def expect(what: str, true: bool) -> None:
    if not true:
        sys.exit(f"FAIL {what}")
    print(f"ok   {what}")


async def create_ndr(settings: Settings) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {settings.tms_api_key.get_secret_value()}"}
    body = {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "Rehearsal Test"}
    async with httpx.AsyncClient(base_url=settings.tms_base_url, headers=headers, timeout=30) as tms:
        for _ in range(8):
            response = await tms.post("/v1/sandbox/ndr", json=body)
            if response.is_success:
                return dict(response.json())
            await asyncio.sleep(4)
    sys.exit("FAIL create a test NDR: the TMS kept refusing")


async def main() -> None:
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else ""
    if not base:
        sys.exit("Usage: uv run python -m scripts.rehearse https://backend-address")
    settings = Settings.load()

    async with (
        httpx.AsyncClient(base_url=base, timeout=20) as customer,
        httpx.AsyncClient(base_url=base, timeout=20) as staff,
        TMSClient(settings.tms_base_url, settings.tms_api_key) as tms,
    ):
        expect("backend and database are up", (await customer.get("/health")).json() == {"database": "ok"})
        expect("the console gets its numbers", (await staff.get("/operations/metrics")).status_code == 200)

        ndr = await create_ndr(settings)
        print("ok   test NDR created in the TMS")

        async def contacted() -> bool | None:
            page = await staff.get("/operations/conversations", params={"awb": ndr["awb"]})
            return True if page.is_success and page.json()["total"] == 1 else None

        await until("the system found it and opened a chat", contacted, 180)
        started = await staff.post("/conversations", json={"ndr_id": ndr["ndr_id"]})
        token = {"X-Chat-Token": started.json()["token"]}

        async def read() -> dict[str, Any]:
            return dict((await customer.get("/chat", headers=token)).raise_for_status().json())

        async def say(message: dict[str, str]) -> None:
            (await customer.post("/chat/messages", json=message, headers=token)).raise_for_status()

        async def asks_day() -> list[dict[str, str]] | None:
            chat = await read()
            return chat["slots"] or None

        async def asks_yes() -> bool | None:
            chat = await read()
            return True if any(choice["value"] == "yes" for choice in chat["choices"]) else None

        await say({"type": "text", "text": "Please deliver it again"})
        slots = await until("the assistant understood and offered times", asks_day, 60)
        tomorrow = (datetime.now(IST).date() + timedelta(days=1)).isoformat()
        chosen = next(slot for slot in slots if slot["date"] >= tomorrow)
        await say({"type": "slot", "date": chosen["date"], "slot": chosen["slot"]})
        await until("it asked to confirm", asks_yes, 60)
        await say({"type": "choice", "value": "yes"})

        async def confirmed() -> bool | None:
            texts = [message["body"] for message in (await read())["messages"]]
            return True if any(text.startswith("Confirmed.") for text in texts) else None

        await until("the customer was told it is confirmed", confirmed, 180)

        try:
            shipment = await tms.get_shipment(ndr["awb"])
        except TMSError as exc:
            sys.exit(f"FAIL read the shipment back: {exc}")
        booked = shipment.next_attempt
        expect(
            "the TMS has exactly that day and slot",
            booked is not None
            and (booked.date.isoformat(), booked.slot) == (chosen["date"], chosen["slot"])
            and shipment.status == "REATTEMPT_SCHEDULED",
        )
    print("\nRehearsal passed.")


if __name__ == "__main__":
    asyncio.run(main())
