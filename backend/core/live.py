"""Tells open pages that something was saved, so they never have to keep asking.

A page holds one request open (server-sent events). Every commit that touches a watched table wakes
it. This lives in memory, which is enough because one process runs the whole backend.
"""

import asyncio
import contextlib
import signal
from collections.abc import AsyncIterator, Iterator
from typing import Any

from fastapi.responses import StreamingResponse
from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

from core.db import Sessions

HEARTBEAT = 15.0  # proxies cut connections that stay silent
MAX_LISTENERS = 500
TOPICS = {
    "conversations": "chats",
    "messages": "chats",
    "rescue_cases": "chats",
    "tms_operations": "chats",
    "opt_outs": "chats",
    "audit_events": "chats",
    "shipment_checks": "chats",
    "brand_settings": "chats",
    "ingestion_runs": "ingestion",
    "ndr_events": "ingestion",
    "ndr_quarantine": "ingestion",
}


class Listener:
    def __init__(self) -> None:
        self.pending: set[str] = set()
        self.wake = asyncio.Event()
        self.closed = False

    async def next(self) -> set[str] | None:
        """The topics that changed, an empty set when it is time for a heartbeat, or None at shutdown."""
        try:
            await asyncio.wait_for(self.wake.wait(), HEARTBEAT)
        except TimeoutError:
            return set()
        self.wake.clear()
        changed, self.pending = self.pending, set()
        return None if self.closed else changed


class Changes:
    def __init__(self) -> None:
        self._listeners: set[Listener] = set()
        self._closed = False

    @property
    def full(self) -> bool:
        return self._closed or len(self._listeners) >= MAX_LISTENERS

    @contextlib.contextmanager
    def listen(self) -> Iterator[Listener]:
        listener = Listener()
        self._listeners.add(listener)
        try:
            yield listener
        finally:
            self._listeners.discard(listener)

    def publish(self, topics: set[str]) -> None:
        for listener in self._listeners:
            listener.pending |= topics
            listener.wake.set()

    def close(self) -> None:
        """End every open page request. Otherwise the server waits for them forever when it stops."""
        self._closed = True
        for listener in self._listeners:
            listener.closed = True
            listener.wake.set()

    def watch(self, sessions: Sessions) -> None:
        """Publish after every commit made through these sessions. Nothing is sent for a rollback."""
        watched = type("WatchedSession", (Session,), {})
        sessions.configure(sync_session_class=watched)

        def note(session: Session, tables: Iterator[Any]) -> None:
            topics = {TOPICS[table.name] for table in tables if table.name in TOPICS}
            session.info.setdefault("changed", set()).update(topics)

        def after_flush(session: Session, _: Any) -> None:
            objects = (*session.new, *session.dirty, *session.deleted)
            note(session, (item.__table__ for item in objects))

        def on_execute(state: ORMExecuteState) -> None:
            if state.is_insert or state.is_update or state.is_delete:
                note(state.session, iter([state.statement.table]))  # type: ignore[attr-defined]

        def after_commit(session: Session) -> None:
            if topics := session.info.pop("changed", None):
                self.publish(topics)

        def after_rollback(session: Session) -> None:
            session.info.pop("changed", None)

        event.listen(watched, "after_flush", after_flush)
        event.listen(watched, "do_orm_execute", on_execute)
        event.listen(watched, "after_commit", after_commit)
        event.listen(watched, "after_rollback", after_rollback)

    def close_on_exit(self) -> None:
        """The server waits for open requests before it tells the app to stop, so listen for the signal."""
        loop = asyncio.get_running_loop()
        for number in (signal.SIGINT, signal.SIGTERM):
            before = signal.getsignal(number)

            def stop(sig: int, frame: Any, before: Any = before) -> None:
                loop.call_soon_threadsafe(self.close)
                if callable(before):
                    before(sig, frame)

            with contextlib.suppress(ValueError):  # not the main thread, as in some tests
                signal.signal(number, stop)


def stream(events: AsyncIterator[str]) -> StreamingResponse:
    # no-transform: a proxy that compresses would hold messages back.
    headers = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(events, media_type="text/event-stream", headers=headers)


def message(data: str) -> str:
    return f"data: {data}\n\n"


BEAT = ": still here\n\n"
