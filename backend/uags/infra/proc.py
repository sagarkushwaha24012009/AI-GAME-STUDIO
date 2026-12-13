"""Subprocess runner with no shell=True, env allowlist, timeout, tree kill, and output cap.

Layer: L5 infrastructure (Ch. 6.6, Ch. 13.5, Ch. 39.1).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from uags.errors import AppError, ErrorCode

ENV_ALLOWLIST_DEFAULT = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "COMSPEC", "OS")


class CancellationToken:
    """Cooperative cancellation token checked before and during I/O steps."""

    def __init__(self) -> None:
        self._cancelled = False
        self._event = asyncio.Event()

    def cancel(self) -> None:
        self._cancelled = True
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    async def wait(self) -> None:
        await self._event.wait()


@dataclass(frozen=True)
class ProcessResult:
    """Captured outcome of an external process execution."""

    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    truncated: bool = False
    timed_out: bool = False
    cancelled: bool = False


def build_clean_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Construct an allowlisted process environment without leaking UAGS secrets."""
    env: dict[str, str] = {}
    for key in ENV_ALLOWLIST_DEFAULT:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    if extra_env:
        for k, v in extra_env.items():
            if k.upper() in {"UAGS_SESSION_TOKEN"}:
                continue
            env[k] = v
    return env


def _kill_process_tree(pid: int) -> None:
    """Terminate a process and all descendants reliably on Windows or POSIX."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


async def _read_stream_capped(
    stream: asyncio.StreamReader | None,
    cap_bytes: int,
    on_line: Callable[[str], None] | None = None,
) -> tuple[str, bool]:
    if stream is None:
        return "", False
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while True:
        line = await stream.readline()
        if not line:
            break
        if on_line is not None:
            on_line(line.decode("utf-8", errors="replace").rstrip("\r\n"))
        if total < cap_bytes:
            remaining = cap_bytes - total
            if len(line) > remaining:
                chunks.append(line[:remaining])
                total += remaining
                truncated = True
            else:
                chunks.append(line)
                total += len(line)
        else:
            truncated = True
    return b"".join(chunks).decode("utf-8", errors="replace"), truncated


async def run_process(
    argv: list[str],
    cwd: Path,
    timeout_s: int = 300,
    extra_env: dict[str, str] | None = None,
    max_output_bytes: int = 1_048_576,
    cancel_token: CancellationToken | None = None,
    cancel_grace_s: float = 5.0,
    on_stdout: Callable[[str], None] | None = None,
    on_stderr: Callable[[str], None] | None = None,
) -> ProcessResult:
    """Spawn a subprocess strictly via argv (never shell=True) with bounded output and tree kill."""
    if not argv or not isinstance(argv, list):
        raise AppError(
            ErrorCode.SEC_002,
            "Process command must be a non-empty argv list.",
            hint="Provide an explicit executable and argument list.",
        )
    if cancel_token and cancel_token.is_cancelled:
        return ProcessResult(
            exit_code=-1,
            stdout="",
            stderr="",
            duration_s=0.0,
            cancelled=True,
        )

    env = build_clean_env(extra_env)
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    t0 = time.monotonic()

    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=creationflags,
    )

    stdout_task = asyncio.create_task(_read_stream_capped(proc.stdout, max_output_bytes, on_stdout))
    stderr_task = asyncio.create_task(_read_stream_capped(proc.stderr, max_output_bytes, on_stderr))
    wait_task = asyncio.create_task(proc.wait())

    timed_out = False
    cancelled = False

    try:
        if cancel_token is not None:
            cancel_wait = asyncio.create_task(cancel_token.wait())
            done, pending = await asyncio.wait(
                {wait_task, cancel_wait},
                timeout=timeout_s,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if cancel_wait in pending:
                cancel_wait.cancel()
            if not done:
                timed_out = True
            elif cancel_wait in done and wait_task not in done:
                cancelled = True
        else:
            await asyncio.wait_for(wait_task, timeout=timeout_s)
    except TimeoutError:
        timed_out = True

    if timed_out or cancelled:
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=cancel_grace_s)
        except (TimeoutError, ProcessLookupError):
            if proc.pid:
                _kill_process_tree(proc.pid)
            await proc.wait()

    stdout_text, out_trunc = await stdout_task
    stderr_text, err_trunc = await stderr_task
    duration = time.monotonic() - t0
    exit_code = proc.returncode if proc.returncode is not None else -1

    return ProcessResult(
        exit_code=exit_code,
        stdout=stdout_text,
        stderr=stderr_text,
        duration_s=round(duration, 3),
        truncated=out_trunc or err_trunc,
        timed_out=timed_out,
        cancelled=cancelled,
    )
