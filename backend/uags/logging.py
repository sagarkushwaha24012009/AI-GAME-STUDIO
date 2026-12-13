"""Structured JSON logging with mandatory secret redaction and in-memory ring buffer.

Layer: infrastructure/observability (Ch. 31.2, Ch. 39.1).
"""

from __future__ import annotations

import logging
import re
import threading
from collections import deque
from datetime import UTC
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import structlog

SECRET_PATTERN = re.compile(
    r"(?i)(token|api[_-]?key|secret|password|authorization|bearer)\s*([=:]|\s+)\s*\S+"
)
SENSITIVE_KEYS = {
    "token",
    "authorization",
    "api_key",
    "apikey",
    "secret",
    "password",
    "bootstrap_token",
    "ui_token",
    "session_token",
}

_RING_LOCK = threading.Lock()
_LOG_RING: deque[dict[str, Any]] = deque(maxlen=20_000)


def redact_value(value: Any) -> Any:
    """Redact credential-like substrings inside strings, lists, and dicts."""
    if isinstance(value, str):
        return SECRET_PATTERN.sub(r"\1\2[redacted]", value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in SENSITIVE_KEYS:
                out[k] = "[redacted]"
            else:
                out[k] = redact_value(v)
        return out
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value


def redact_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Structlog processor that strips secrets before any sink receives the event."""
    for key in list(event_dict.keys()):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = "[redacted]"
        else:
            event_dict[key] = redact_value(event_dict[key])
    return event_dict


def ring_buffer_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Copy structured log entry into the bounded in-memory ring buffer."""
    with _RING_LOCK:
        _LOG_RING.append(dict(event_dict))
    return event_dict


def tail_logs(limit: int = 200, level: str | None = None, job_id: str | None = None) -> list[dict[str, Any]]:
    """Return recent structured log entries from the in-memory ring buffer."""
    with _RING_LOCK:
        items = list(_LOG_RING)
    if level:
        lvl = level.lower()
        items = [x for x in items if str(x.get("level", "")).lower() == lvl]
    if job_id:
        items = [x for x in items if x.get("job_id") == job_id]
    return items[-limit:]


def clear_log_ring() -> None:
    """Clear in-memory ring buffer (useful in tests)."""
    with _RING_LOCK:
        _LOG_RING.clear()


def configure_logging(logs_dir: Path | None = None, level: str = "info") -> None:
    """Configure stdlib + structlog JSON logging with 10 MB x 10 rotating file handler."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        from datetime import datetime

        stamp = datetime.now(UTC).strftime("%Y%m%d")
        log_file = logs_dir / f"backend-{stamp}.log"
        file_handler = RotatingFileHandler(
            log_file, maxBytes=10 * 1024 * 1024, backupCount=10, encoding="utf-8"
        )
        handlers.append(file_handler)

    logging.basicConfig(
        format="%(message)s",
        level=numeric_level,
        handlers=handlers,
        force=True,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_processor,
            ring_buffer_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
