"""Workflow CRUD, version publishing, and validation service (Ch. 12)."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid, prefixed_id
from uags.infra.db import Database
from uags.infra.fs import sha256_bytes
from uags.infra.models import WorkflowRow, WorkflowVersionRow
from uags.services.permissions.audit import AuditService
from uags.services.tools.registry import ToolRegistry
from uags.services.workflows.validator import (
    dry_run_workflow,
    parse_workflow_dict,
    validate_workflow,
)


class WorkflowService:
    """Persists workflow drafts, immutable published versions, and runs DAG validation."""

    def __init__(
        self,
        db: Database,
        audit: AuditService,
        tool_registry: ToolRegistry,
        known_roles: set[str] | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.audit = audit
        self.tool_registry = tool_registry
        self.known_roles = known_roles
        self.clock = clock or default_clock

    def create_workflow(
        self,
        *,
        name: str,
        draft: dict[str, Any],
        project_id: str | None = None,
        workflow_id: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        wid = workflow_id or str(draft.get("id") or prefixed_id("wf"))
        payload = dict(draft)
        payload["id"] = wid
        payload.setdefault("name", name)
        now = self.clock.now()
        row = WorkflowRow(
            id=wid,
            project_id=project_id,
            name=name.strip() or wid,
            draft_json=json.dumps(payload, ensure_ascii=False),
            published_version=0,
            created_at=now,
            updated_at=now,
        )
        with self.db.write_session() as session:
            if session.get(WorkflowRow, wid) is not None:
                raise AppError(ErrorCode.GEN_002, f"Workflow {wid!r} already exists")
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(actor, "workflow.created", subject=wid, detail={"project_id": project_id})
        return self._serialize(row)

    def list_workflows(self, project_id: str | None = None) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            stmt = select(WorkflowRow).order_by(desc(WorkflowRow.updated_at))
            if project_id:
                stmt = stmt.where(WorkflowRow.project_id == project_id)
            rows = session.exec(stmt).all()
        return [self._serialize(r) for r in rows]

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            row = session.get(WorkflowRow, workflow_id)
            if row is None:
                raise AppError(ErrorCode.WF_001, f"Workflow {workflow_id!r} not found")
            return self._serialize(row)

    def update_draft(
        self,
        workflow_id: str,
        *,
        draft: dict[str, Any],
        name: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        payload = dict(draft)
        payload["id"] = workflow_id
        now = self.clock.now()
        with self.db.write_session() as session:
            row = session.get(WorkflowRow, workflow_id)
            if row is None:
                raise AppError(ErrorCode.WF_001, f"Workflow {workflow_id!r} not found")
            if name is not None:
                row.name = name.strip() or row.name
            payload.setdefault("name", row.name)
            row.draft_json = json.dumps(payload, ensure_ascii=False)
            row.updated_at = now
            session.add(row)
            session.commit()
            session.refresh(row)
        self.audit.append(actor, "workflow.updated", subject=workflow_id)
        return self._serialize(row)

    def validate_payload(self, draft: dict[str, Any]) -> dict[str, Any]:
        doc = parse_workflow_dict(draft)
        report = validate_workflow(
            doc,
            tool_registry=self.tool_registry,
            known_roles=self.known_roles,
        )
        return report.to_dict()

    def dry_run_payload(self, draft: dict[str, Any]) -> dict[str, Any]:
        doc = parse_workflow_dict(draft)
        return dry_run_workflow(
            doc,
            tool_registry=self.tool_registry,
            known_roles=self.known_roles,
        )

    def publish(self, workflow_id: str, *, note: str | None = None, actor: str = "user") -> dict[str, Any]:
        wf = self.get_workflow(workflow_id)
        draft = wf["draft"]
        doc = parse_workflow_dict(draft)
        report = validate_workflow(
            doc,
            tool_registry=self.tool_registry,
            known_roles=self.known_roles,
        )
        if not report.valid:
            raise AppError(
                ErrorCode.WF_002,
                "Cannot publish invalid workflow",
                details={"issues": [i.to_dict() for i in report.issues]},
            )
        canonical = json.dumps(draft, sort_keys=True, ensure_ascii=False)
        digest = sha256_bytes(canonical.encode("utf-8"))
        now = self.clock.now()
        with self.db.write_session() as session:
            row = session.get(WorkflowRow, workflow_id)
            assert row is not None
            new_ver = row.published_version + 1
            ver_row = WorkflowVersionRow(
                id=new_uuid(),
                workflow_id=workflow_id,
                version=new_ver,
                content_json=canonical,
                content_sha256=digest,
                note=note,
                created_at=now,
            )
            row.published_version = new_ver
            row.updated_at = now
            session.add(ver_row)
            session.add(row)
            session.commit()

        self.audit.append(actor, "workflow.published", subject=workflow_id, detail={"version": new_ver, "sha256": digest})
        return {"workflow_id": workflow_id, "version": new_ver, "sha256": digest}

    def get_published_draft(self, workflow_id: str, version: int | None = None) -> dict[str, Any]:
        with self.db.read_session() as session:
            wf = session.get(WorkflowRow, workflow_id)
            if wf is None:
                raise AppError(ErrorCode.WF_001, f"Workflow {workflow_id!r} not found")
            if version is None:
                if wf.published_version <= 0:
                    return json.loads(wf.draft_json or "{}")
                version = wf.published_version
            ver = session.exec(
                select(WorkflowVersionRow).where(
                    WorkflowVersionRow.workflow_id == workflow_id,
                    WorkflowVersionRow.version == version,
                )
            ).first()
            if ver is None:
                raise AppError(ErrorCode.WF_001, f"Workflow {workflow_id!r} version {version} not found")
            return json.loads(ver.content_json)

    @staticmethod
    def _serialize(row: WorkflowRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "project_id": row.project_id,
            "name": row.name,
            "draft": json.loads(row.draft_json or "{}"),
            "published_version": row.published_version,
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
        }
