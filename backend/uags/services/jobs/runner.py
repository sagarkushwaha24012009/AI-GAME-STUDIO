"""Job handler contract, runtime context, and built-in handlers (Ch. 13)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from uags.errors import AppError, ErrorCode
from uags.infra.proc import CancellationToken


@dataclass(slots=True)
class JobContext:
    job_id: str
    project_id: str | None
    params: dict[str, Any]
    cancel_token: CancellationToken
    checkpoint: Callable[[int, str, dict[str, Any] | None], None]
    log: Callable[[str, str, str], None]

    def ensure_not_cancelled(self) -> None:
        if self.cancel_token.is_cancelled:
            raise AppError(ErrorCode.JOB_003, f"Job {self.job_id} was cancelled")


JobHandler = Callable[[JobContext], Awaitable[dict[str, Any]]]


async def demo_sleep_handler(ctx: JobContext) -> dict[str, Any]:
    """Built-in deterministic multi-step job handler for progress/cancel/guard tests."""
    steps = max(1, int(ctx.params.get("steps", 3)))
    delay_s = max(0.0, float(ctx.params.get("step_delay_s", 0.05)))
    completed: list[int] = []
    for seq in range(1, steps + 1):
        ctx.ensure_not_cancelled()
        ctx.log("info", f"Starting demo step {seq}/{steps}", "stdout")
        if delay_s > 0:
            # Sleep in small chunks so cooperative cancellation responds quickly
            elapsed = 0.0
            while elapsed < delay_s:
                ctx.ensure_not_cancelled()
                slice_s = min(0.05, delay_s - elapsed)
                await asyncio.sleep(slice_s)
                elapsed += slice_s
        ctx.ensure_not_cancelled()
        ctx.checkpoint(seq, f"step_{seq}", {"step": seq, "total": steps})
        completed.append(seq)
    return {"completed_steps": completed, "total": steps}
