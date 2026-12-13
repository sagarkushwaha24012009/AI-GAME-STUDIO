"""Hash-chained append-only audit log service (Ch. 18.6, Ch. 32)."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.domain.audit import (
    GENESIS_HASH,
    AuditRecordView,
    canonical_json,
    compute_audit_hash,
    verify_audit_chain,
)
from uags.ids import new_ulid
from uags.infra.db import Database
from uags.infra.models import AuditEventRow
from uags.logging import redact_value


class AuditService:
    """Appends tamper-evident hash-chained events and verifies chain integrity."""

    def __init__(self, db: Database, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or default_clock

    def append(
        self,
        actor: str,
        action: str,
        subject: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> AuditEventRow:
        clean_detail = redact_value(detail or {})
        detail_json = canonical_json(clean_detail)
        with self.db.write_session() as session:
            last = session.exec(
                select(AuditEventRow).order_by(desc(AuditEventRow.id)).limit(1)
            ).first()
            prev_hash = last.hash if last is not None else GENESIS_HASH
            event_id = new_ulid()
            ts = self.clock.now()
            ts_iso = ts.isoformat()
            digest = compute_audit_hash(
                prev_hash=prev_hash,
                event_id=event_id,
                ts_iso=ts_iso,
                actor=actor,
                action=action,
                subject=subject,
                detail_json=detail_json,
            )
            row = AuditEventRow(
                id=event_id,
                ts=ts,
                actor=actor,
                action=action,
                subject=subject,
                detail_json=detail_json,
                prev_hash=prev_hash,
                hash=digest,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def list_events(
        self,
        limit: int = 200,
        action: str | None = None,
        actor: str | None = None,
    ) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            stmt = select(AuditEventRow).order_by(desc(AuditEventRow.id)).limit(limit)
            if action:
                stmt = stmt.where(AuditEventRow.action == action)
            if actor:
                stmt = stmt.where(AuditEventRow.actor == actor)
            rows = session.exec(stmt).all()
        return [
            {
                "id": r.id,
                "ts": r.ts.isoformat(),
                "actor": r.actor,
                "action": r.action,
                "subject": r.subject,
                "detail": json.loads(r.detail_json or "{}"),
                "prev_hash": r.prev_hash,
                "hash": r.hash,
            }
            for r in rows
        ]

    def verify_chain(self) -> dict[str, Any]:
        with self.db.read_session() as session:
            rows = session.exec(select(AuditEventRow).order_by(AuditEventRow.id)).all()
        views = [
            AuditRecordView(
                id=r.id,
                ts_iso=r.ts.isoformat(),
                actor=r.actor,
                action=r.action,
                subject=r.subject,
                detail_json=r.detail_json,
                prev_hash=r.prev_hash,
                hash=r.hash,
            )
            for r in rows
        ]
        ok, bad_id = verify_audit_chain(views)
        return {
            "ok": ok,
            "count": len(views),
            "first_bad_id": bad_id,
            "head_hash": views[-1].hash if views else GENESIS_HASH,
        }
