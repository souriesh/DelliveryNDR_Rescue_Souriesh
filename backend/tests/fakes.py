"""Offline stand-ins shared by the tests. Nothing here touches the network."""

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
