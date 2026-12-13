"""FastAPI dependency helpers and standard API response envelopes (Ch. 9.2)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from uags.clock import default_clock


def get_container(request: Request) -> Any:
    return request.app.state.container


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def ok_response(data: Any, request: Request, meta_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "request_id": get_request_id(request),
        "timestamp": default_clock.now().isoformat(),
    }
    if meta_extra:
        meta.update(meta_extra)
    return {"data": data, "meta": meta}
