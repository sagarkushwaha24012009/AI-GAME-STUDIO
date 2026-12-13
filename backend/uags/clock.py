"""Injectable UTC clock for deterministic testing (expiry, retention, timeouts).

Layer: shared utility (Ch. 8.4, Ch. 39.1).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime


class Clock:
    """Thread-safe injectable clock returning timezone-aware UTC datetimes."""

    def __init__(self, provider: Callable[[], datetime] | None = None) -> None:
        self._provider = provider or (lambda: datetime.now(UTC))

    def now(self) -> datetime:
        dt = self._provider()
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def set_provider(self, provider: Callable[[], datetime]) -> None:
        self._provider = provider


class FakeClock(Clock):
    """Mutable deterministic clock for unit tests (e.g. approval expiry, retention)."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._current = initial or datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
        super().__init__(lambda: self._current)

    def advance(self, seconds: float) -> datetime:
        from datetime import timedelta

        self._current = self._current + timedelta(seconds=seconds)
        return self._current


default_clock = Clock()
