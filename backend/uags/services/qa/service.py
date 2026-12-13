"""QA test runner tracking and reproducible build provenance service (Ch. 29)."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.models import BuildRow, TestCaseResultRow, TestRunRow
from uags.services.permissions.audit import AuditService
from uags.services.projects.service import ProjectService


class QaAndBuildService:
    """Persists and queries automated project QA test runs and build provenance."""

    def __init__(
        self,
        db: Database,
        projects: ProjectService,
        audit: AuditService,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.projects = projects
        self.audit = audit
        self.clock = clock or default_clock

    def list_test_runs(self, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        self.projects.get_project(project_id)
        with self.db.read_session() as session:
            rows = session.exec(
                select(TestRunRow)
                .where(TestRunRow.project_id == project_id)
                .order_by(desc(TestRunRow.created_at))
                .limit(limit)
            ).all()
        return [
            {
                "id": r.id,
                "project_id": r.project_id,
                "suite": r.suite,
                "status": r.status,
                "exit_code": r.exit_code,
                "duration_s": r.duration_s,
                "evidence_rel_path": r.evidence_rel_path,
                "commit_sha": r.commit_sha,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def record_test_run(
        self,
        project_id: str,
        *,
        suite: str,
        status: str,
        exit_code: int,
        duration_s: float,
        evidence_rel_path: str,
        cases: list[dict[str, Any]] | None = None,
        commit_sha: str | None = None,
    ) -> dict[str, Any]:
        run_id = new_uuid()
        now = self.clock.now()
        row = TestRunRow(
            id=run_id,
            project_id=project_id,
            suite=suite,
            status=status,
            exit_code=exit_code,
            duration_s=duration_s,
            evidence_rel_path=evidence_rel_path,
            commit_sha=commit_sha,
            created_at=now,
        )
        with self.db.write_session() as session:
            session.add(row)
            for c in cases or []:
                session.add(
                    TestCaseResultRow(
                        id=new_uuid(),
                        test_run_id=run_id,
                        name=str(c.get("name", "case")),
                        status=str(c.get("status", "unknown")),
                        duration_s=float(c.get("duration_s", 0.0)),
                        evidence_path=c.get("evidence_path"),
                    )
                )
            session.commit()
        self.audit.append("system", "qa.run_recorded", subject=run_id, detail={"suite": suite, "status": status})
        return {"id": run_id, "project_id": project_id, "suite": suite, "status": status}

    def list_builds(self, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        self.projects.get_project(project_id)
        with self.db.read_session() as session:
            rows = session.exec(
                select(BuildRow)
                .where(BuildRow.project_id == project_id)
                .order_by(desc(BuildRow.created_at))
                .limit(limit)
            ).all()
        return [
            {
                "id": b.id,
                "project_id": b.project_id,
                "job_id": b.job_id,
                "target": b.target,
                "status": b.status,
                "artifact_path": b.artifact_path,
                "artifact_sha256": b.artifact_sha256,
                "provenance": json.loads(b.provenance_json or "{}"),
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ]
