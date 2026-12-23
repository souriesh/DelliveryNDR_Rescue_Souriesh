import asyncio
import json
import logging
import threading
from datetime import date
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from pydantic import SecretStr

from integrations.tms.client import (
    DEFAULT_RETRY_AFTER,
    MAX_ATTEMPTS,
    TMSAuthError,
    TMSBadResponse,
    TMSClient,
    TMSError,
    TMSInvalidRequest,
    TMSRateLimited,
    TMSRejected,
    TMSUnavailable,
)
from integrations.tms.models import Slot
from integrations.tms.rate_limit import PausedTooLong, RateLimiter
from tests.fakes import API_KEY, FakeTime, make_client

AWB = "DLV1"
LINE1 = "221B Secret Street"
STATE = {
    "awb": AWB,
    "status": "NDR",
    "next_attempt": None,
    "address": {"line1": LINE1, "city": "Mumbai", "pincode": "400021"},
    "payment_mode": "COD",
    "payment_link": None,
    "opted_out": False,
}
PAGE = {"data": [{"ndr_id": "N1"}], "page": 1, "per_page": 50, "total": 1, "next_page": None}


def error(status, code, **headers):
    return httpx.Response(status, json={"error": {"code": code, "message": "m"}}, headers=headers)


def ok(body):
    return httpx.Response(200, json=body)


def run(call, *replies):
    """Run one client call against scripted replies. Returns result/error, requests and clock."""
    fake, requests, queue = FakeTime(), [], list(replies)

    def handler(request):
        requests.append(request)
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def main():
        async with make_client(handler, fake) as client:
            try:
                return await call(client)
            except (TMSError, ValueError) as exc:
                return exc

    return asyncio.run(main()), requests, fake


def book(client, key="key-1"):
    return client.schedule_reattempt(
        AWB, day=date(2026, 12, 24), slot=Slot.MORNING, note="n", idempotency_key=key
    )


# Requests


def test_list_ndrs_sends_auth_and_paging():
    page, requests, _ = run(lambda c: c.list_ndrs(page=3), ok(PAGE))
    assert page.data == [{"ndr_id": "N1"}]
    assert requests[0].headers["Authorization"] == "Bearer secret-key"
    assert dict(requests[0].url.params) == {"status": "open", "page": "3", "per_page": "50"}


@pytest.mark.parametrize(
    "call, action, body",
    [
        (book, "reattempt", {"date": "2026-12-24", "slot": "morning", "note": "n"}),
        (
            lambda c: c.update_address(
                AWB, line1="a", landmark="b", city="c", pincode="400021", idempotency_key="key-1"
            ),
            "address",
            {"line1": "a", "landmark": "b", "city": "c", "pincode": "400021"},
        ),
        (lambda c: c.switch_to_prepaid(AWB, idempotency_key="key-1"), "payment-mode", {"mode": "prepaid"}),
        (lambda c: c.mark_rto(AWB, reason="r", idempotency_key="key-1"), "rto", {"reason": "r"}),
        (lambda c: c.opt_out(AWB, idempotency_key="key-1"), "opt-out", {}),
    ],
)
def test_write_requests(call, action, body):
    state, requests, _ = run(call, ok(STATE))
    assert state.awb == AWB
    assert requests[0].method == "POST"
    assert requests[0].url.path == f"/v1/shipments/{AWB}/{action}"
    assert requests[0].headers["Idempotency-Key"] == "key-1"
    assert json.loads(requests[0].content) == body


def test_write_without_key_is_never_sent():
    result, requests, _ = run(lambda c: book(c, key=" "), ok(STATE))
    assert isinstance(result, ValueError)
    assert requests == []


# Retries


@pytest.mark.parametrize(
    "failure", [error(500, "INTERNAL"), httpx.ReadTimeout("t"), error(429, "RATE_LIMITED")]
)
def test_transient_failure_is_retried_with_the_same_key(failure):
    result, requests, _ = run(book, failure, ok(STATE))
    assert result.awb == AWB
    assert [r.headers["Idempotency-Key"] for r in requests] == ["key-1", "key-1"]


@pytest.mark.parametrize("failure", [error(500, "INTERNAL"), httpx.ReadTimeout("t")])
def test_retries_are_bounded_and_a_failed_write_is_unknown(failure):
    result, requests, _ = run(book, failure)
    assert isinstance(result, TMSUnavailable)
    assert result.outcome_unknown
    assert len(requests) == MAX_ATTEMPTS


def test_a_failed_read_has_no_unknown_outcome():
    result, _, _ = run(lambda c: c.list_ndrs(), error(500, "INTERNAL"))
    assert isinstance(result, TMSUnavailable)
    assert not result.outcome_unknown


def test_backoff_doubles_with_jitter():
    _, _, fake = run(lambda c: c.list_ndrs(), error(500, "INTERNAL"))
    assert len(fake.slept) == MAX_ATTEMPTS - 1
    for slept, base in zip(fake.slept, [0.5, 1, 2, 4], strict=True):
        assert base * 0.5 <= slept <= base * 1.5


@pytest.mark.parametrize("call", [lambda c: c.list_ndrs(), book])
def test_decoding_error_is_retried(call):
    reply = ok(PAGE) if call is not book else ok(STATE)
    result, requests, _ = run(call, httpx.DecodingError("bad gzip"), reply)
    assert not isinstance(result, Exception)
    assert len(requests) == 2


def test_decoding_error_on_a_read_has_no_unknown_outcome():
    result, requests, _ = run(lambda c: c.list_ndrs(), httpx.DecodingError("bad gzip"))
    assert type(result) is TMSUnavailable
    assert not result.outcome_unknown
    assert len(requests) == MAX_ATTEMPTS


def test_decoding_error_on_a_write_is_unknown_and_keeps_its_key():
    result, requests, _ = run(book, httpx.DecodingError("bad gzip"))
    assert type(result) is TMSUnavailable
    assert result.outcome_unknown
    assert {r.headers["Idempotency-Key"] for r in requests} == {"key-1"}


def test_real_undecodable_body_is_handled():
    """httpx itself raises DecodingError here, rather than the test raising it."""

    def corrupt(request):
        stream = httpx.ByteStream(b"not gzip")
        return httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=stream)

    async def main():
        async with make_client(corrupt, FakeTime()) as client:
            await book(client)

    with pytest.raises(TMSUnavailable, match="DecodingError") as caught:
        asyncio.run(main())
    assert caught.value.outcome_unknown


@pytest.mark.parametrize("failure", [httpx.LocalProtocolError("x"), httpx.UnsupportedProtocol("x")])
def test_unsendable_request_is_not_retried(failure):
    result, requests, _ = run(book, failure)
    assert type(result) is TMSInvalidRequest
    assert not result.outcome_unknown
    assert len(requests) == 1


# Retry-After

NOW = FakeTime().now


def rate_limited(value):
    return error(429, "RATE_LIMITED", **{"Retry-After": value})


@pytest.mark.parametrize(
    "value, expected",
    [
        ("42", 42),
        ("0", 0),
        ("120", 120),
        (formatdate(NOW + 30, usegmt=True), 30),
        (formatdate(NOW - 30, usegmt=True), 0),
    ],
)
def test_valid_retry_after_is_waited_in_full(value, expected):
    result, requests, fake = run(lambda c: c.list_ndrs(), rate_limited(value), ok(PAGE))
    assert not isinstance(result, Exception)
    assert len(requests) == 2
    assert sum(fake.slept) == pytest.approx(expected)


@pytest.mark.parametrize(
    "value",
    ["", "soon", "-5", "nan", "inf", "-inf", "1e3", "1_0", "9" * 400, "Wed, 99 Foo 2026 99:99:99 GMT"],
)
def test_invalid_retry_after_falls_back_to_the_default(value):
    result, requests, fake = run(lambda c: c.list_ndrs(), rate_limited(value), ok(PAGE))
    assert not isinstance(result, Exception)
    assert len(requests) == 2
    assert sum(fake.slept) == pytest.approx(DEFAULT_RETRY_AFTER)


def test_missing_retry_after_falls_back_to_the_default():
    _, _, fake = run(lambda c: c.list_ndrs(), error(429, "RATE_LIMITED"), ok(PAGE))
    assert sum(fake.slept) == pytest.approx(DEFAULT_RETRY_AFTER)


@pytest.mark.parametrize("value", ["121", "300", formatdate(NOW + 3600, usegmt=True)])
def test_retry_after_beyond_the_limit_fails_without_retrying(value):
    result, requests, fake = run(book, rate_limited(value), ok(STATE))
    assert type(result) is TMSRateLimited
    assert result.retry_after > 120
    assert not result.outcome_unknown
    assert len(requests) == 1
    assert fake.slept == []


def test_long_pause_blocks_later_calls_until_it_can_be_waited_out():
    async def call(client):
        for _ in range(2):
            with pytest.raises(TMSRateLimited):
                await client.list_ndrs()
        await fake_sleep(client, 200)
        return await client.list_ndrs()

    async def fake_sleep(client, seconds):
        await client._sleep(seconds)

    result, requests, fake = run(call, rate_limited("300"), ok(PAGE))
    assert result.total == 1
    assert len(requests) == 2
    assert sum(fake.slept) == pytest.approx(300)


def test_long_pause_after_a_failed_write_is_still_unknown():
    result, _, _ = run(book, error(500, "INTERNAL"), rate_limited("300"))
    assert type(result) is TMSRateLimited
    assert result.outcome_unknown


# Permanent failures and bad responses


@pytest.mark.parametrize(
    "status, code, expected",
    [
        (401, "UNAUTHORIZED", TMSAuthError),
        (403, "FORBIDDEN", TMSAuthError),
        (409, "OPTED_OUT", TMSRejected),
        (422, "BAD_DATE", TMSRejected),
    ],
)
def test_permanent_errors_are_not_retried(status, code, expected):
    result, requests, _ = run(book, error(status, code))
    assert type(result) is expected
    assert result.code == code
    assert not result.outcome_unknown
    assert len(requests) == 1


def test_rejection_after_a_failed_write_is_still_unknown():
    result, _, _ = run(book, error(500, "INTERNAL"), error(409, "OPTED_OUT"))
    assert isinstance(result, TMSRejected)
    assert result.outcome_unknown


def test_response_for_another_shipment_is_an_error():
    result, _, _ = run(book, ok({**STATE, "awb": "DLV2"}))
    assert isinstance(result, TMSBadResponse)
    assert result.outcome_unknown


@pytest.mark.parametrize("reply", [httpx.Response(200, text="<html>"), ok({"awb": AWB})])
def test_malformed_response(reply):
    result, _, _ = run(book, reply)
    assert isinstance(result, TMSBadResponse)


# Privacy


def test_customer_data_and_key_stay_out_of_errors_reprs_and_logs(caplog):
    caplog.set_level("DEBUG")
    bad = {**STATE, "address": {"line1": [LINE1], "city": "Mumbai", "pincode": "400021"}}
    failed, _, _ = run(book, error(500, "INTERNAL"), ok(bad))
    good, _, _ = run(book, ok({**STATE, "payment_link": "https://pay.test/x"}))
    text = f"{failed!r} {failed.__cause__!r} {failed.__context__!r} {good!r} {caplog.text}"
    assert "address.line1" in str(failed)
    for secret in (LINE1, "400021", "pay.test", "secret-key"):
        assert secret not in text


def test_key_is_not_attached_to_an_unsendable_request_error():
    leaky = httpx.LocalProtocolError(f"Illegal header value b'Bearer {API_KEY}'")
    result, _, _ = run(book, leaky)
    assert type(result) is TMSInvalidRequest
    assert result.__cause__ is None
    assert result.__context__ is None


def test_debug_logs_over_real_http_hold_no_customer_data(caplog):
    """MockTransport skips the layer that logs the most, so use a local server."""
    phone = "9999988888"
    page = {**PAGE, "data": [{"ndr_id": "N1", "customer": {"phone": phone}, "address": {"line1": LINE1}}]}

    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.dumps(page if self.path.startswith("/v1/ndr") else STATE).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = reply

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    caplog.set_level(logging.DEBUG)

    async def main():
        async with TMSClient(f"http://127.0.0.1:{server.server_port}", SecretStr(API_KEY)) as client:
            fetched = await client.list_ndrs()
            await client.update_address(
                AWB, line1=LINE1, landmark="Temple", city="Mumbai", pincode="400021", idempotency_key="k"
            )
            return fetched

    try:
        fetched = asyncio.run(main())
    finally:
        server.shutdown()
        server.server_close()

    assert fetched.data[0]["customer"]["phone"] == phone
    assert "httpcore" in {r.name.split(".")[0] for r in caplog.records}  # debug logging was really on
    text = caplog.text + repr(fetched)
    for secret in (phone, LINE1, "400021", "Temple", API_KEY):
        assert secret not in text


# Rate limiter


def test_limiter_never_exceeds_the_window():
    fake = FakeTime()
    limiter = RateLimiter(limit=3, background_limit=2, clock=fake.clock, sleep=fake.sleep)
    times = []

    async def main():
        for _ in range(10):
            await limiter.acquire()
            times.append(fake.now)

    asyncio.run(main())
    assert all(later - earlier >= 60 for earlier, later in zip(times, times[3:]))


def test_polling_leaves_room_for_customer_calls():
    fake = FakeTime()
    limiter = RateLimiter(limit=3, background_limit=2, clock=fake.clock, sleep=fake.sleep)

    async def main():
        await limiter.acquire(background=True)
        await limiter.acquire(background=True)
        await limiter.acquire()
        assert fake.slept == []
        await limiter.acquire(background=True)
        assert sum(fake.slept) == pytest.approx(60)

    asyncio.run(main())


def test_concurrent_calls_stay_within_the_limit():
    fake = FakeTime()
    limiter = RateLimiter(limit=5, clock=fake.clock, sleep=fake.sleep)
    times = []

    async def one():
        await limiter.acquire()
        times.append(fake.now)

    async def main():
        await asyncio.gather(*(one() for _ in range(20)))

    asyncio.run(main())
    assert len(times) == 20
    assert max(sum(start <= t < start + 60 for t in times) for start in times) <= 5


def test_limiter_refuses_a_pause_that_is_too_long():
    fake = FakeTime()
    limiter = RateLimiter(max_pause=10, clock=fake.clock, sleep=fake.sleep)
    limiter.pause(11)
    with pytest.raises(PausedTooLong):
        asyncio.run(limiter.acquire())
    assert fake.slept == []
