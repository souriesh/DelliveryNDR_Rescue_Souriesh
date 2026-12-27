"""Offline stand-ins shared by the tests. Nothing here touches the network."""

import json
from collections.abc import Callable

import httpx
from pydantic import SecretStr

from integrations.tms.client import TMSClient
from integrations.tms.rate_limit import RateLimiter

API_KEY = "secret-key"


class FakeTime:
    """A clock that only moves when something sleeps."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def make_client(handler: Callable[[httpx.Request], httpx.Response], fake: FakeTime) -> TMSClient:
    return TMSClient(
        "https://tms.test",
        SecretStr(API_KEY),
        limiter=RateLimiter(clock=fake.clock, sleep=fake.sleep),
        transport=httpx.MockTransport(handler),
        sleep=fake.sleep,
        wall_clock=fake.clock,
    )


class FakeFeed:
    """Pages a list the way the TMS does. `before` can change the list between calls."""

    def __init__(self, records, before=None):
        self.records = records
        self.before = before or {}
        self.pages = []

    def __call__(self, request):
        assert request.url.params["status"] == "open"
        size, page = int(request.url.params["per_page"]), int(request.url.params["page"])
        self.pages.append(page)
        if change := self.before.get(len(self.pages)):
            change(self.records)
        rest = len(self.records) > page * size
        data = self.records[(page - 1) * size : page * size]
        return reply(data, page=page, total=len(self.records), next_page=page + 1 if rest else None)


def reply(data, *, page, total, next_page):
    return httpx.Response(200, json={"data": data, "page": page, "total": total, "next_page": next_page})


class FakeTMS:
    """One shipment that behaves like the real TMS, including what it fails to prevent.

    It accepts a second booking and a booking after RTO. `faults` maps a path ending to what
    happens on its next calls: "500" or "timeout" before the write, "lost" after it took effect.
    """

    def __init__(self, awb="DLV1"):
        self.awb = awb
        self.state = {
            "awb": awb,
            "status": "NDR",
            "next_attempt": None,
            "address": {"line1": "old", "city": "Mumbai", "pincode": "400021"},
            "payment_mode": "COD",
            "opted_out": False,
        }
        self.served = ("4",)  # how the pincodes that we deliver to begin
        self.faults = {}
        self.replies = {}  # by idempotency key
        self.calls = []  # (action, key) for every write received
        self.applied = []  # (action, body) for every write that took effect

    def __call__(self, request):
        action = request.url.path.rsplit("/", 1)[-1]
        fault = self.faults[action].pop(0) if self.faults.get(action) else None
        if request.method == "POST":
            self.calls.append((action, request.headers["Idempotency-Key"]))
        if fault == "500":
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}})
        if fault == "timeout":
            raise httpx.ReadTimeout("slow")
        if isinstance(fault, int):
            return httpx.Response(fault, json={"error": {"code": f"CODE_{fault}"}})
        if "/pincodes/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "pincode": action,
                    "valid": action != "999998",
                    "serviceable": action.startswith(self.served),
                },
            )
        if request.method == "GET":
            return httpx.Response(200, json=self.state | {"timeline": []})

        key = request.headers["Idempotency-Key"]
        if key not in self.replies:
            body = json.loads(request.content)
            if self.state["opted_out"] and action in ("reattempt", "rto"):
                return httpx.Response(409, json={"error": {"code": "OPTED_OUT"}})
            self.applied.append((action, body))
            self._apply(action, body)
            self.replies[key] = dict(self.state)
        if fault == "lost":
            raise httpx.ReadTimeout("applied, but the answer was lost")
        return httpx.Response(200, json=self.replies[key])

    def _apply(self, action, body):
        match action:
            case "reattempt":
                booked = {"date": body["date"], "slot": body["slot"]}
                self.state |= {"status": "REATTEMPT_SCHEDULED", "next_attempt": booked}
            case "address":
                self.state["address"] = body
            case "payment-mode":
                self.state |= {"payment_mode": "PREPAID_PENDING", "payment_link": "https://pay.test/SECRET"}
            case "rto":
                self.state["status"] = "RTO_CONFIRMED"
            case "opt-out":
                self.state["opted_out"] = True

    def actions(self):
        return [action for action, _ in self.applied]
