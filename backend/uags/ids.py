"""ID generation helpers (UUIDv4 for user-facing entities, ULID for chronological events/audits).

Layer: shared infrastructure/domain utility (Ch. 8.4, Ch. 39.1).
"""

from __future__ import annotations

import os
import threading
import time
import uuid

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_LOCK = threading.Lock()
_LAST_MS = 0
_LAST_RAND = bytearray(10)


def new_uuid() -> str:
    """Return a canonical lowercase UUIDv4 string."""
    return str(uuid.uuid4())


def _encode_base32(data: bytes, length: int) -> str:
    value = int.from_bytes(data, "big")
    chars: list[str] = []
    for _ in range(length):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid(timestamp_ms: int | None = None) -> str:
    """Generate a monotonic 26-character Crockford Base32 ULID string."""
    global _LAST_MS, _LAST_RAND
    ms = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    with _LOCK:
        if ms <= _LAST_MS:
            ms = _LAST_MS
            # Increment 80-bit random component for strict monotonicity
            carry = 1
            for i in range(9, -1, -1):
                total = _LAST_RAND[i] + carry
                _LAST_RAND[i] = total & 0xFF
                carry = total >> 8
            rand_bytes = bytes(_LAST_RAND)
        else:
            _LAST_MS = ms
            rand_bytes = os.urandom(10)
            _LAST_RAND = bytearray(rand_bytes)
    ts_part = _encode_base32(ms.to_bytes(6, "big"), 10)
    rand_part = _encode_base32(rand_bytes, 16)
    return ts_part + rand_part


def prefixed_id(prefix: str) -> str:
    """Generate a ULID with a short domain prefix (e.g., 'as_', 'bk_', 'gr_')."""
    return f"{prefix}{new_ulid()}"
