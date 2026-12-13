"""Server-Sent Events endpoint with replay (`since` / `Last-Event-ID`) and heartbeats (Ch. 9.6)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from uags.api.deps import get_container, ok_response

router = APIRouter(tags=["events"])


@router.get("/events/history")
async def events_history(request: Request, since: int = 0, limit: int = 200):
    c = get_container(request)
    items = [
        {"seq": e.seq, "type": e.event_type, "payload": e.payload, "created_at": e.created_at}
        for e in c.events.list_since(since_seq=since, limit=limit)
    ]
    return ok_response(items, request)


@router.get("/events")
async def stream_events(request: Request, since: int | None = None):
    c = get_container(request)
    last_id_hdr = request.headers.get("Last-Event-ID")
    effective_since = since
    if effective_since is None and last_id_hdr and last_id_hdr.isdigit():
        effective_since = int(last_id_hdr)

    async def event_gen() -> AsyncIterator[str]:
        gen = c.events.subscribe(since_seq=effective_since).__aiter__()
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(gen.__anext__(), timeout=15.0)
                    yield evt.to_sse()
                except TimeoutError:
                    yield ": keepalive\n\n"
                except StopAsyncIteration:
                    break
        finally:
            await gen.aclose()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
