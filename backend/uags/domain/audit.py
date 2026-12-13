"""Audit hash-chain computation and tamper verification.

Layer: L4 pure domain (Ch. 8.4.3, Ch. 39.2).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

GENESIS_HASH = "0" * 64


def canonical_json(data: Any) -> str:
    """Deterministic JSON encoding with sorted keys and compact separators."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_audit_hash(
    prev_hash: str,
    event_id: str,
    ts_iso: str,
    actor: str,
    action: str,
    subject: str | None,
    detail_json: str,
) -> str:
    """Compute SHA-256 over prev_hash + canonical JSON of the audit record."""
    payload = canonical_json(
        {
            "id": event_id,
            "ts": ts_iso,
            "actor": actor,
            "action": action,
            "subject": subject,
            "detail_json": detail_json,
        }
    )
    digest = hashlib.sha256(f"{prev_hash}:{payload}".encode()).hexdigest()
    return digest


@dataclass(frozen=True)
class AuditRecordView:
    """Immutable view of an audit record for chain verification."""

    id: str
    ts_iso: str
    actor: str
    action: str
    subject: str | None
    detail_json: str
    prev_hash: str
    hash: str


def verify_audit_chain(records: Sequence[AuditRecordView]) -> tuple[bool, str | None]:
    """Verify hash chain from the first record. Returns (valid, first_bad_id)."""
    expected_prev = GENESIS_HASH
    for rec in records:
        if rec.prev_hash != expected_prev:
            return False, rec.id
        expected_hash = compute_audit_hash(
            prev_hash=rec.prev_hash,
            event_id=rec.id,
            ts_iso=rec.ts_iso,
            actor=rec.actor,
            action=rec.action,
            subject=rec.subject,
            detail_json=rec.detail_json,
        )
        if rec.hash != expected_hash:
            return False, rec.id
        expected_prev = rec.hash
    return True, None
