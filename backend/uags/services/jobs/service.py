"""Durable job queue, priority scheduler, resource admission, and checkpoint lifecycle (Ch. 13)."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.domain.job import assert_job_transition
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.memory import ResourceGovernor
from uags.infra.models import JobLogRow, JobRow, JobStepRow
from uags.infra.proc import CancellationToken
from uags.logging import redact_value
from uags.services.jobs.runner import JobContext, JobHandler, demo_sleep_handler
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService


class JobService:
    """Durable background job scheduler enforcing resource caps and cooperative cancellation."""

    def __init__(
        self,
        db: Database,
        governor: ResourceGovernor,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
        light_slots: int = 4,
        heavy_slots: int = 1,
    ) -> None:
        self.db = db
        self.governor = governor
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock
        self.light_slots = max(1, light_slots)
        self.heavy_slots = max(1, heavy_slots)

        self._handlers: dict[str, JobHandler] = {"demo.sleep": demo_sleep_handler}
        self._active_tasks: dict[str, asyncio.Task[None]] = {}
        self._active_classes: dict[str, str] = {}
        self._cancel_tokens: dict[str, CancellationToken] = {}
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task[None] | None = None
        self._stopping = False

    def register_handler(self, job_type: str, handler: JobHandler) -> None:
        self._handlers[job_type] = handler

    async def start(self) -> None:
        self._stopping = False
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._scheduler_loop(), name="uags-job-scheduler")

    async def stop(self) -> None:
        self._stopping = True
        for tok in self._cancel_tokens.values():
            tok.cancel()
        self._wake.set()
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
        for t in list(self._active_tasks.values()):
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t

    def submit(
        self,
        job_type: str,
        *,
        params: dict[str, Any] | None = None,
        project_id: str | None = None,
        job_class: str = "light",
        priority: int = 5,
        estimated_peak_mb: int = 128,
        timeout_seconds: int = 600,
        max_attempts: int = 1,
        idempotency_key: str | None = None,
        created_by: str = "user",
    ) -> dict[str, Any]:
        if job_type not in self._handlers:
            raise AppError(ErrorCode.JOB_001, f"Unknown job type {job_type!r}")
        if job_class not in {"light", "heavy"}:
            raise AppError(ErrorCode.GEN_003, f"Invalid job_class {job_class!r}")

        if idempotency_key:
            with self.db.read_session() as session:
                existing = session.exec(
                    select(JobRow).where(
                        JobRow.type == job_type,
                        JobRow.idempotency_key == idempotency_key,
                        JobRow.state.in_(["queued", "running", "succeeded"]),
                    )
                ).first()
                if existing is not None:
                    return self._serialize(existing)

        now = self.clock.now()
        row = JobRow(
            id=new_uuid(),
            project_id=project_id,
            type=job_type,
            job_class=job_class,
            state="queued",
            priority=priority,
            idempotency_key=idempotency_key,
            params_json=json.dumps(params or {}, ensure_ascii=False, default=str),
            attempt=0,
            max_attempts=max(1, max_attempts),
            timeout_seconds=max(1, timeout_seconds),
            estimated_peak_mb=max(32, estimated_peak_mb),
            created_by=created_by,
            created_at=now,
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(created_by, "job.submitted", subject=row.id, detail={"type": job_type, "class": job_class})
        data = self._serialize(row)
        if self.events:
            self.events.publish("job.updated", data)
        self._wake.set()
        return data

    def list_jobs(
        self,
        *,
        project_id: str | None = None,
        state: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            stmt = select(JobRow).order_by(desc(JobRow.created_at)).limit(limit)
            if project_id:
                stmt = stmt.where(JobRow.project_id == project_id)
            if state:
                stmt = stmt.where(JobRow.state == state)
            rows = session.exec(stmt).all()
        return [self._serialize(r) for r in rows]

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Job {job_id!r} not found")
            return self._serialize(row)

    def get_steps(self, job_id: str) -> list[dict[str, Any]]:
        self.get_job(job_id)
        with self.db.read_session() as session:
            rows = session.exec(
                select(JobStepRow).where(JobStepRow.job_id == job_id).order_by(JobStepRow.seq)
            ).all()
        return [
            {
                "id": s.id,
                "seq": s.seq,
                "name": s.name,
                "state": s.state,
                "checkpoint": json.loads(s.checkpoint_json) if s.checkpoint_json else None,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
            }
            for s in rows
        ]

    def get_logs(self, job_id: str, since_seq: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        self.get_job(job_id)
        with self.db.read_session() as session:
            rows = session.exec(
                select(JobLogRow)
                .where(JobLogRow.job_id == job_id, JobLogRow.seq > since_seq)
                .order_by(JobLogRow.seq)
                .limit(limit)
            ).all()
        return [
            {
                "seq": r.seq,
                "ts": r.ts.isoformat(),
                "stream": r.stream,
                "level": r.level,
                "line": r.line,
            }
            for r in rows
        ]

    def cancel(self, job_id: str, *, actor: str = "user") -> dict[str, Any]:
        now = self.clock.now()
        with self.db.write_session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Job {job_id!r} not found")
            cur = row.state
            if cur in {"succeeded", "failed", "cancelled"}:
                return self._serialize(row)
            row.cancel_requested = True
            if cur in {"queued", "running", "interrupted"}:
                assert_job_transition(cur, "cancelled")
                row.state = "cancelled"
                row.finished_at = now
                row.error_code = ErrorCode.JOB_003.value
                row.error_message = "Cancelled"
            session.add(row)
            session.commit()
            session.refresh(row)

        tok = self._cancel_tokens.get(job_id)
        if tok is not None:
            tok.cancel()
        self.audit.append(actor, "job.cancel_requested", subject=job_id)
        data = self._serialize(row)
        if self.events:
            self.events.publish("job.updated", data)
        return data

    def retry(self, job_id: str, *, actor: str = "user") -> dict[str, Any]:
        with self.db.write_session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Job {job_id!r} not found")
            if row.state not in {"failed", "cancelled", "interrupted"}:
                raise AppError(ErrorCode.GEN_002, f"Cannot retry job in state {row.state!r}")
            new_row = JobRow(
                id=new_uuid(),
                project_id=row.project_id,
                type=row.type,
                job_class=row.job_class,
                state="queued",
                priority=row.priority,
                params_json=row.params_json,
                max_attempts=row.max_attempts,
                timeout_seconds=row.timeout_seconds,
                estimated_peak_mb=row.estimated_peak_mb,
                queue_reason=f"Retry of {row.id}",
                created_by=actor,
                created_at=self.clock.now(),
            )
            session.add(new_row)
            session.commit()
            session.refresh(new_row)
            row = new_row

        self.audit.append(actor, "job.retried", subject=job_id)
        data = self._serialize(row)
        if self.events:
            self.events.publish("job.updated", data)
        self._wake.set()
        return data

    async def schedule_once(self) -> int:
        """Attempt one scheduling pass (also directly callable in unit tests)."""
        light_running = sum(1 for c in self._active_classes.values() if c == "light")
        heavy_running = sum(1 for c in self._active_classes.values() if c == "heavy")

        with self.db.read_session() as session:
            queued = session.exec(
                select(JobRow)
                .where(JobRow.state == "queued")
                .order_by(JobRow.priority, JobRow.created_at)
            ).all()

        launched = 0
        for row in queued:
            if row.id in self._active_tasks:
                continue
            if row.job_class == "heavy":
                if heavy_running >= self.heavy_slots:
                    self._set_queue_reason(row.id, f"Waiting for heavy slot ({heavy_running}/{self.heavy_slots})")
                    continue
                ok, reason, _warn = self.governor.can_admit_heavy(row.estimated_peak_mb)
                if not ok:
                    self._set_queue_reason(row.id, reason or "Insufficient free RAM")
                    continue
                heavy_running += 1
            else:
                if light_running >= self.light_slots:
                    continue
                light_running += 1

            self._launch_job(row)
            launched += 1
        return launched

    def _set_queue_reason(self, job_id: str, reason: str) -> None:
        with self.db.write_session() as session:
            row = session.get(JobRow, job_id)
            if row and row.state == "queued" and row.queue_reason != reason:
                row.queue_reason = reason[:500]
                session.add(row)
                session.commit()

    def _launch_job(self, row: JobRow) -> None:
        now = self.clock.now()
        with self.db.write_session() as session:
            db_row = session.get(JobRow, row.id)
            if db_row is None or db_row.state != "queued":
                return
            assert_job_transition("queued", "running")
            db_row.state = "running"
            db_row.attempt += 1
            db_row.started_at = db_row.started_at or now
            db_row.heartbeat_at = now
            db_row.queue_reason = None
            session.add(db_row)
            session.commit()
            session.refresh(db_row)

        if self.events:
            self.events.publish("job.updated", self._serialize(db_row))

        tok = CancellationToken()
        self._cancel_tokens[row.id] = tok
        self._active_classes[row.id] = row.job_class
        task = asyncio.create_task(self._run_job(db_row, tok), name=f"job-{row.id[:8]}")
        self._active_tasks[row.id] = task

    async def _run_job(self, row: JobRow, tok: CancellationToken) -> None:
        handler = self._handlers[row.type]
        params = json.loads(row.params_json or "{}")
        log_seq = 0

        def checkpoint_cb(seq: int, name: str, data: dict[str, Any] | None) -> None:
            now = self.clock.now()
            with self.db.write_session() as session:
                existing = session.exec(
                    select(JobStepRow).where(JobStepRow.job_id == row.id, JobStepRow.seq == seq)
                ).first()
                step = existing or JobStepRow(id=new_uuid(), job_id=row.id, seq=seq, name=name)
                step.name = name
                step.state = "succeeded"
                step.checkpoint_json = json.dumps(data or {}, ensure_ascii=False, default=str)
                step.started_at = step.started_at or now
                step.finished_at = now
                job_obj = session.get(JobRow, row.id)
                if job_obj:
                    job_obj.heartbeat_at = now
                    session.add(job_obj)
                session.add(step)
                session.commit()

        def log_cb(level: str, line: str, stream: str = "stdout") -> None:
            nonlocal log_seq
            log_seq += 1
            clean_line = str(redact_value(line))[:4000]
            with self.db.write_session() as session:
                session.add(
                    JobLogRow(
                        job_id=row.id,
                        seq=log_seq,
                        ts=self.clock.now(),
                        stream=stream,
                        level=level,
                        line=clean_line,
                    )
                )
                session.commit()
            if self.events:
                self.events.publish(
                    "job.log",
                    {"job_id": row.id, "seq": log_seq, "level": level, "stream": stream, "line": clean_line},
                )

        ctx = JobContext(
            job_id=row.id,
            project_id=row.project_id,
            params=params,
            cancel_token=tok,
            checkpoint=checkpoint_cb,
            log=log_cb,
        )

        final_state = "succeeded"
        result_data: dict[str, Any] | None = None
        err_code: str | None = None
        err_msg: str | None = None

        try:
            result_data = await asyncio.wait_for(handler(ctx), timeout=row.timeout_seconds)
            if tok.is_cancelled:
                final_state = "cancelled"
                err_code = ErrorCode.JOB_003.value
                err_msg = "Cancelled"
        except TimeoutError:
            final_state = "failed"
            err_code = ErrorCode.JOB_002.value
            err_msg = f"Job timed out after {row.timeout_seconds}s"
        except asyncio.CancelledError:
            final_state = "cancelled"
            err_code = ErrorCode.JOB_003.value
            err_msg = "Cancelled"
        except AppError as exc:
            if exc.code == ErrorCode.JOB_003 or tok.is_cancelled:
                final_state = "cancelled"
            else:
                final_state = "failed"
            err_code = exc.code.value
            err_msg = exc.message
        except Exception as exc:
            final_state = "cancelled" if tok.is_cancelled else "failed"
            err_code = ErrorCode.GEN_001.value
            err_msg = str(exc)

        now = self.clock.now()
        with self.db.write_session() as session:
            db_row = session.get(JobRow, row.id)
            if db_row is not None:
                cur = db_row.state
                if final_state != cur:
                    with contextlib.suppress(Exception):
                        assert_job_transition(cur, final_state)
                db_row.state = final_state
                db_row.finished_at = now
                db_row.heartbeat_at = now
                if result_data is not None:
                    db_row.result_json = json.dumps(redact_value(result_data), ensure_ascii=False, default=str)
                db_row.error_code = err_code
                db_row.error_message = err_msg[:4000] if err_msg else None
                session.add(db_row)
                session.commit()
                session.refresh(db_row)
                serialized = self._serialize(db_row)
            else:
                serialized = {"id": row.id, "state": final_state}

        self._active_tasks.pop(row.id, None)
        self._active_classes.pop(row.id, None)
        self._cancel_tokens.pop(row.id, None)
        self.audit.append("system", f"job.{final_state}", subject=row.id, detail={"error_code": err_code})
        if self.events:
            self.events.publish("job.updated", serialized)
        self._wake.set()

    async def _scheduler_loop(self) -> None:
        while not self._stopping:
            try:
                await self.schedule_once()
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), timeout=0.5)
                self._wake.clear()
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(0.5)

    @staticmethod
    def _serialize(row: JobRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "project_id": row.project_id,
            "type": row.type,
            "job_class": row.job_class,
            "state": row.state,
            "priority": row.priority,
            "attempt": row.attempt,
            "max_attempts": row.max_attempts,
            "estimated_peak_mb": row.estimated_peak_mb,
            "cancel_requested": row.cancel_requested,
            "queue_reason": row.queue_reason,
            "params": json.loads(row.params_json or "{}"),
            "result": json.loads(row.result_json) if row.result_json else None,
            "error_code": row.error_code,
            "error_message": row.error_message,
            "created_by": row.created_by,
            "created_at": row.created_at.isoformat(),
            "started_at": row.started_at.isoformat() if row.started_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        }
