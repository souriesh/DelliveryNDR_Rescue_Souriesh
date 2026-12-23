import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable


class PausedTooLong(Exception):
    """The TMS asked for a longer pause than max_pause."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f"Paused for {seconds:.0f}s")
        self.seconds = seconds


class RateLimiter:
    """Sliding one-minute window shared by every call that uses one API key.

    Background calls (polling) may only fill part of the window. The rest stays
    free for customer-facing calls, so a long feed scan never delays a booking.
    """

    WINDOW = 60.0

    def __init__(
        self,
        limit: int = 28,  # the TMS allows 30; the margin absorbs clock differences
        background_limit: int = 20,
        max_pause: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._limit = limit
        self._background_limit = background_limit
        self._max_pause = max_pause
        self._clock = clock
        self._sleep = sleep
        self._sent: deque[float] = deque()
        self._paused_until = 0.0

    async def acquire(self, *, background: bool = False) -> None:
        """Wait for a free slot. Raises PausedTooLong rather than waiting past max_pause."""
        limit = self._background_limit if background else self._limit
        # No await between the check and the append, so tasks cannot race here.
        while (wait := self._wait_time(limit)) > 0:
            await self._sleep(wait)
        self._sent.append(self._clock())

    def pause(self, seconds: float) -> None:
        """Hold all calls, after the TMS answered 429."""
        self._paused_until = max(self._paused_until, self._clock() + seconds)

    def _wait_time(self, limit: int) -> float:
        now = self._clock()
        if self._paused_until - now > self._max_pause:
            raise PausedTooLong(self._paused_until - now)
        while self._sent and self._sent[0] + self.WINDOW <= now:
            self._sent.popleft()
        wait = self._paused_until - now
        if len(self._sent) >= limit:
            wait = max(wait, self._sent[-limit] + self.WINDOW - now)
        return wait
