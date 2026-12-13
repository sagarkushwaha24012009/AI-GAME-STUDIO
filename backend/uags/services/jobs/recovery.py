"""Startup recovery for orphaned jobs interrupted by backend shutdown/crash (Ch. 13.7)."""

from __future__ import annotations

from sqlmodel import select

from uags.clock import Clock, default_clock
from uags.errors import ErrorCode
from uags.infra.db import Database
from uags.infra.models import JobRow
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService


def recover_interrupted_jobs(
    db: Database,
    audit: AuditService,
    events: EventBus | None = None,
    clock: Clock | None = None,
) -> list[str]:
    """Mark jobs left in active transient states as `interrupted` at startup."""
    now = (clock or default_clock).now()
    recovered: list[str] = []
    with db.write_session() as session:
        rows = session.exec(
            select(JobRow).where(JobRow.state.in_(["running", "awaiting_approval"]))
        ).all()
        for row in rows:
            row.state = "interrupted"
            row.error_code = ErrorCode.JOB_004.value
            row.error_message = "Job interrupted by process shutdown before completion; retry to resume."
            row.finished_at = now
            session.add(row)
            recovered.append(row.id)
        if recovered:
            session.commit()

    for jid in recovered:
        audit.append("system", "job.interrupted", subject=jid)
        if events:
            events.publish("job.updated", {"id": jid, "state": "interrupted"})
    return recovered
