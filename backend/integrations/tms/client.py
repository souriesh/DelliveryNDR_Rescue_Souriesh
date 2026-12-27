"""The only code that talks to the Dellivery TMS."""

import asyncio
import logging
import math
import random
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date
from email.utils import parsedate_to_datetime
from typing import Any, Self
from urllib.parse import quote

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from integrations.tms.models import NDRPage, Pincode, Shipment, ShipmentState, Slot, TestNDR
from integrations.tms.rate_limit import PausedTooLong, RateLimiter

log = logging.getLogger(__name__)
# httpx logs full URLs at INFO, which would include AWBs and pincodes.
logging.getLogger("httpx").setLevel(logging.WARNING)

MAX_ATTEMPTS = 5
MAX_BACKOFF = 8.0
DEFAULT_RETRY_AFTER = 5.0  # used when a 429 has no usable Retry-After


class TMSError(Exception):
    """Base error.

    outcome_unknown is True when a write may have been applied. Retry it with
    the same idempotency key, or check the shipment timeline.
    """

    def __init__(self, message: str, *, outcome_unknown: bool = False) -> None:
        super().__init__(message)
        self.outcome_unknown = outcome_unknown


class TMSUnavailable(TMSError):
    """Still failing after all retries."""


class TMSRateLimited(TMSUnavailable):
    """The TMS asked for a longer wait than we allow. Nothing is sent until it has passed."""

    def __init__(self, retry_after: float, *, outcome_unknown: bool = False) -> None:
        super().__init__(f"TMS asked us to wait {retry_after:.0f}s", outcome_unknown=outcome_unknown)
        self.retry_after = retry_after


class TMSInvalidRequest(TMSError):
    """The request could not be sent as built. Retrying will not help."""


class TMSBadResponse(TMSError):
    """The TMS answered with something we do not recognise."""


class TMSRejected(TMSError):
    """A permanent 4xx. Retrying will not help."""

    def __init__(self, status: int, code: str, *, outcome_unknown: bool = False) -> None:
        super().__init__(f"TMS rejected the request: {status} {code}", outcome_unknown=outcome_unknown)
        self.status = status
        self.code = code


class TMSAuthError(TMSRejected):
    """The API key is missing or invalid."""


class TMSClient:
    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        *,
        limiter: RateLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self._limiter = limiter or RateLimiter()
        self._sleep = sleep
        self._wall_clock = wall_clock
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            timeout=httpx.Timeout(20.0, connect=5.0),
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    # Reads

    async def list_ndrs(self, *, status: str = "open", page: int = 1, per_page: int = 50) -> NDRPage:
        params = {"status": status, "page": page, "per_page": per_page}
        return await self._request("GET", "/v1/ndr", NDRPage, params=params, background=True)

    async def find_ndrs(self, awb: str) -> NDRPage:
        """Every NDR of one shipment, open or closed. Only here does each record carry a `status`."""
        return await self._request("GET", "/v1/ndr", NDRPage, params={"awb": awb, "per_page": 50})

    async def get_shipment(self, awb: str, *, background: bool = False) -> Shipment:
        path = f"/v1/shipments/{quote(awb, safe='')}"
        shipment = await self._request("GET", path, Shipment, background=background)
        self._check_awb(shipment, awb, is_write=False)
        return shipment

    async def check_pincode(self, pincode: str) -> Pincode:
        return await self._request("GET", f"/v1/pincodes/{quote(pincode, safe='')}", Pincode)

    async def create_test_ndr(self, *, reason_code: str, language: str) -> str:
        """Sandbox only. Returns the new NDR ID. A retry can create a second one, which does no harm."""
        body = {"reason_code": reason_code, "language": language, "customer_name": "Test Customer"}
        return (await self._request("POST", "/v1/sandbox/ndr", TestNDR, body=body)).ndr_id

    # Writes. The caller must save the idempotency key before calling, and use
    # it for one operation only: the TMS ignores the body of any repeated key.

    async def schedule_reattempt(
        self, awb: str, *, day: date, slot: Slot, note: str, idempotency_key: str
    ) -> ShipmentState:
        body = {"date": day.isoformat(), "slot": slot.value, "note": note}
        return await self._write(awb, "reattempt", body, idempotency_key)

    async def update_address(
        self, awb: str, *, line1: str, landmark: str | None, city: str, pincode: str, idempotency_key: str
    ) -> ShipmentState:
        body = {"line1": line1, "city": city, "pincode": pincode}
        if landmark:
            body["landmark"] = landmark
        return await self._write(awb, "address", body, idempotency_key)

    async def switch_to_prepaid(self, awb: str, *, idempotency_key: str) -> ShipmentState:
        return await self._write(awb, "payment-mode", {"mode": "prepaid"}, idempotency_key)

    async def mark_rto(self, awb: str, *, reason: str, idempotency_key: str) -> ShipmentState:
        return await self._write(awb, "rto", {"reason": reason}, idempotency_key)

    async def opt_out(self, awb: str, *, idempotency_key: str) -> ShipmentState:
        return await self._write(awb, "opt-out", {}, idempotency_key)

    # Internals

    async def _write(self, awb: str, action: str, body: dict[str, str], key: str) -> ShipmentState:
        if not key.strip():
            raise ValueError("idempotency_key is required")
        path = f"/v1/shipments/{quote(awb, safe='')}/{action}"
        state = await self._request("POST", path, ShipmentState, body=body, key=key)
        self._check_awb(state, awb, is_write=True)
        return state

    @staticmethod
    def _check_awb(state: ShipmentState, awb: str, *, is_write: bool) -> None:
        # Reusing a key on another shipment returns 200 with the first
        # shipment's result and writes nothing.
        if state.awb != awb:
            raise TMSBadResponse("Response is for a different shipment", outcome_unknown=is_write)

    async def _request[M: BaseModel](
        self,
        method: str,
        path: str,
        model: type[M],
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, str] | None = None,
        key: str | None = None,
        background: bool = False,
    ) -> M:
        headers = {"Idempotency-Key": key} if key else None
        maybe_applied = False
        failure = ""
        invalid = ""

        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                await self._limiter.acquire(background=background)
            except PausedTooLong as exc:
                raise TMSRateLimited(exc.seconds, outcome_unknown=maybe_applied) from None
            try:
                response = await self._http.request(method, path, params=params, json=body, headers=headers)
            except (httpx.LocalProtocolError, httpx.UnsupportedProtocol) as exc:
                invalid = type(exc).__name__
                break
            except httpx.RequestError as exc:
                # Includes DecodingError: the TMS answered, so a write may have been applied.
                failure = type(exc).__name__
                maybe_applied = maybe_applied or key is not None
                await self._back_off(attempt)
            else:
                if response.status_code == 429:
                    failure = "429"
                    self._limiter.pause(_retry_after(response, self._wall_clock()))
                elif response.status_code >= 500:
                    failure = str(response.status_code)
                    maybe_applied = maybe_applied or key is not None
                    await self._back_off(attempt)
                else:
                    return _parse(response, model, is_write=key is not None, maybe_applied=maybe_applied)
            log.warning("TMS %s failed (%s), attempt %d/%d", method, failure, attempt, MAX_ATTEMPTS)

        if invalid:
            # Raised here, not in the except block: the original error can quote
            # the Authorization header and must not be attached to this one.
            raise TMSInvalidRequest(f"Request could not be sent ({invalid})", outcome_unknown=maybe_applied)
        raise TMSUnavailable(
            f"TMS unavailable after {MAX_ATTEMPTS} attempts (last: {failure})", outcome_unknown=maybe_applied
        )

    async def _back_off(self, attempt: int) -> None:
        if attempt < MAX_ATTEMPTS:
            delay = min(0.5 * 2 ** (attempt - 1), MAX_BACKOFF)
            await self._sleep(delay * random.uniform(0.5, 1.5))


def _retry_after(response: httpx.Response, now: float) -> float:
    """Seconds to wait. The header is either a number of seconds or an HTTP date."""
    value = response.headers.get("Retry-After", "").strip()
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", value):
        seconds = float(value)
        return seconds if math.isfinite(seconds) else DEFAULT_RETRY_AFTER
    try:
        when = parsedate_to_datetime(value)
    except ValueError:
        return DEFAULT_RETRY_AFTER
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(when.timestamp() - now, 0.0)


def _parse[M: BaseModel](
    response: httpx.Response, model: type[M], *, is_write: bool, maybe_applied: bool
) -> M:
    status = response.status_code
    if status >= 400:
        error = TMSAuthError if status in (401, 403) else TMSRejected
        raise error(status, _error_code(response), outcome_unknown=maybe_applied)
    if status >= 300:
        raise TMSBadResponse(f"Unexpected status {status}", outcome_unknown=is_write)
    try:
        return model.model_validate_json(response.content)
    except ValidationError as exc:
        # Name the bad fields only. Pydantic's own message includes their values.
        fields = sorted({".".join(map(str, e["loc"])) or "body" for e in exc.errors()})
    raise TMSBadResponse(f"Unexpected response shape: {', '.join(fields)}", outcome_unknown=is_write)


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return "UNKNOWN"
