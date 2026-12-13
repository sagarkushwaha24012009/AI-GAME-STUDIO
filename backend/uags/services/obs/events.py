"""Persisted event log and in-process async SSE broadcaster (Ch. 9.6, Ch. 31)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from sqlmodel import select

from uags.infra.db import Database
from uags.infra.models import EventRow
from uags.logging import redact_value


@dataclass(slots=True)
class BroadcastEvent:
    seq: int
    event_type: str
    payload: dict[str, Any]
    created_at: str

    def to_sse(self) -> str:
        data = json.dumps(
            {
                "seq": self.seq,
                "type": self.event_type,
                "payload": self.payload,
                "created_at": self.created_at,
            },
            ensure_ascii=False,
        )
        return f"id: {self.seq}\nevent: {self.event_type}\ndata: {data}\n\n"


class EventBus:
    """Persists events to SQLite `event` table and broadcasts to live SSE listeners."""

    def __init__(self, db: Database, max_queue_size: int = 256) -> None:
        self.db = db
        self.max_queue_size = max_queue_size
        self._subscribers: set[asyncio.Queue[BroadcastEvent]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> BroadcastEvent:
        """Persist an event synchronously inside a DB write session and fan out to SSE queues."""
        clean_payload = redact_value(payload or {})
        payload_json = json.dumps(clean_payload, ensure_ascii=False, default=str)
        with self.db.write_session() as session:
            row = EventRow(event_type=event_type, payload_json=payload_json)
            session.add(row)
            session.commit()
            session.refresh(row)
            seq = int(row.seq or 0)
            created_at = row.created_at.isoformat()

        evt = BroadcastEvent(
            seq=seq,
            event_type=event_type,
            payload=clean_payload,
            created_at=created_at,
        )
        self._fanout(evt)
        return evt

    def _fanout(self, evt: BroadcastEvent) -> None:
        if not self._subscribers:
            return

        def _put_all() -> None:
            dead: list[asyncio.Queue[BroadcastEvent]] = []
            for q in list(self._subscribers):
                try:
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    q.put_nowait(evt)
                except Exception:
                    dead.append(q)
            for q in dead:
                self._subscribers.discard(q)

        try:
            running_loop = asyncio.get_running_loop()
            if self._loop is None or running_loop is self._loop:
                _put_all()
                return
        except RuntimeError:
            pass

        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(_put_all)

    def list_since(self, since_seq: int = 0, limit: int = 500) -> list[BroadcastEvent]:
        """Fetch historical persisted events strictly newer than `since_seq`."""
        with self.db.read_session() as session:
            stmt = (
                select(EventRow)
                .where(EventRow.seq > since_seq)
                .order_by(EventRow.seq)
                .limit(limit)
            )
            rows = session.exec(stmt).all()
        out: list[BroadcastEvent] = []
        for row in rows:
            try:
                payload = json.loads(row.payload_json)
            except json.JSONDecodeError:
                payload = {"raw": row.payload_json}
            out.append(
                BroadcastEvent(
                    seq=int(row.seq or 0),
                    event_type=row.event_type,
                    payload=payload,
                    created_at=row.created_at.isoformat(),
                )
            )
        return out

    async def subscribe(self, since_seq: int | None = None) -> AsyncIterator[BroadcastEvent]:
        """Yield missed events since `since_seq`, then stream live events."""
        q: asyncio.Queue[BroadcastEvent] = asyncio.Queue(maxsize=self.max_queue_size)
        if self._loop is None:
            self._loop = asyncio.get_running_loop()
        self._subscribers.add(q)
        last_sent = since_seq if since_seq is not None else 0
        try:
            if since_seq is not None:
                for missed in self.list_since(since_seq):
                    last_sent = max(last_sent, missed.seq)
                    yield missed
            while True:
                evt = await q.get()
                if evt.seq <= last_sent:
                    continue
                last_sent = evt.seq
                yield evt
        finally:
            self._subscribers.discard(q)
