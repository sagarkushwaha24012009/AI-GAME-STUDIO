"""Project CRUD and workspace-root containment service (Ch. 8, Ch. 29, Ch. 37)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import yaml
from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.config import Settings
from uags.domain.project import is_path_inside_roots
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.fs import atomic_write_bytes, resolve_inside_root
from uags.infra.models import ProjectRow
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService
from uags.services.projects.templates import TemplateService

_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_ALLOWED_ENGINES = {"unity", "godot", "unreal", "blender", "agnostic"}


def _slugify(name: str) -> str:
    s = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return s or "project"


class ProjectService:
    """Manages UAGS projects stored inside configured workspace roots."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        templates: TemplateService,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.templates = templates
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock

    def _allowed_roots(self) -> list[Path]:
        roots = [Path(r).resolve() for r in self.settings.workspace.roots]
        for r in roots:
            r.mkdir(parents=True, exist_ok=True)
        return roots

    def create_project(
        self,
        *,
        name: str,
        engine: str = "agnostic",
        engine_version: str | None = None,
        root_path: str | None = None,
        template_id: str | None = None,
        workspace_mode: str = "owned",
        notes: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 120:
            raise AppError(ErrorCode.GEN_003, "Project name must be between 1 and 120 characters")
        if engine not in _ALLOWED_ENGINES:
            raise AppError(ErrorCode.GEN_003, f"Unsupported engine {engine!r}")
        if workspace_mode not in {"owned", "attached"}:
            raise AppError(ErrorCode.GEN_003, f"Unsupported workspace_mode {workspace_mode!r}")

        roots = self._allowed_roots()
        if root_path:
            candidate = Path(root_path).resolve()
            if not is_path_inside_roots(candidate, roots):
                raise AppError(
                    ErrorCode.FS_001,
                    f"Project path {candidate} escapes configured workspace roots",
                    details={"roots": [str(r) for r in roots]},
                )
        else:
            candidate = (roots[0] / _slugify(clean_name)).resolve()
            if candidate.exists():
                raise AppError(
                    ErrorCode.PROJ_002,
                    f"Directory {candidate} already exists",
                    details={"root_path": str(candidate)},
                )

        # Ensure root uniqueness in DB
        with self.db.read_session() as session:
            existing = session.exec(
                select(ProjectRow).where(ProjectRow.root_path == str(candidate))
            ).first()
            if existing is not None:
                raise AppError(
                    ErrorCode.PROJ_002,
                    f"A project already exists at {candidate}",
                    details={"project_id": existing.id},
                )

        candidate.mkdir(parents=True, exist_ok=True)
        applied_files: list[str] = []
        if template_id:
            applied_files = self.templates.apply_template(template_id, candidate)

        # Write `.uags/project.yaml` inside project root
        meta_path = resolve_inside_root(candidate, ".uags/project.yaml")
        now = self.clock.now()
        pid = new_uuid()
        if not meta_path.exists():
            meta_doc = {
                "schema_version": 1,
                "id": pid,
                "name": clean_name,
                "engine": engine,
                "engine_version": engine_version,
                "template_id": template_id,
                "workspace_mode": workspace_mode,
                "created_at": now.isoformat(),
            }
            atomic_write_bytes(
                meta_path,
                yaml.safe_dump(meta_doc, sort_keys=False).encode("utf-8"),
            )

        row = ProjectRow(
            id=pid,
            name=clean_name,
            root_path=str(candidate),
            engine=engine,
            engine_version=engine_version,
            template_id=template_id,
            workspace_mode=workspace_mode,
            state="active",
            created_at=now,
            updated_at=now,
            last_opened_at=now,
            notes=notes,
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(
            actor,
            "project.created",
            subject=row.id,
            detail={
                "name": row.name,
                "root_path": row.root_path,
                "engine": row.engine,
                "template_id": template_id,
                "applied_count": len(applied_files),
            },
        )
        payload = self._serialize(row)
        if self.events:
            self.events.publish("project.created", payload)
        return payload

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            stmt = select(ProjectRow).order_by(desc(ProjectRow.updated_at))
            if not include_archived:
                stmt = stmt.where(ProjectRow.state != "archived")
            rows = session.exec(stmt).all()
        return [self._serialize(r) for r in rows]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            row = session.get(ProjectRow, project_id)
            if row is None:
                raise AppError(ErrorCode.PROJ_001, f"Project {project_id!r} not found")
            return self._serialize(row)

    def get_project_root(self, project_id: str) -> Path:
        data = self.get_project(project_id)
        root = Path(data["root_path"]).resolve()
        if not is_path_inside_roots(root, self._allowed_roots()):
            raise AppError(ErrorCode.FS_001, f"Project root {root} is outside workspace roots")
        return root

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        notes: str | None = None,
        state: str | None = None,
        engine_version: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        now = self.clock.now()
        with self.db.write_session() as session:
            row = session.get(ProjectRow, project_id)
            if row is None:
                raise AppError(ErrorCode.PROJ_001, f"Project {project_id!r} not found")
            if name is not None:
                clean = name.strip()
                if not clean:
                    raise AppError(ErrorCode.GEN_003, "Project name cannot be empty")
                row.name = clean
            if notes is not None:
                row.notes = notes
            if state is not None:
                if state not in {"active", "archived"}:
                    raise AppError(ErrorCode.GEN_003, f"Invalid state {state!r}")
                row.state = state
            if engine_version is not None:
                row.engine_version = engine_version
            row.updated_at = now
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(actor, "project.updated", subject=project_id)
        payload = self._serialize(row)
        if self.events:
            self.events.publish("project.updated", payload)
        return payload

    def delete_project(
        self,
        project_id: str,
        *,
        confirm_name: str,
        delete_files: bool = False,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Remove a project record (and optionally delete owned files) after typed confirmation."""
        with self.db.write_session() as session:
            row = session.get(ProjectRow, project_id)
            if row is None:
                raise AppError(ErrorCode.PROJ_001, f"Project {project_id!r} not found")
            if confirm_name != row.name:
                raise AppError(
                    ErrorCode.GEN_003,
                    "Typed confirmation name does not match project name",
                )
            root = Path(row.root_path).resolve()
            mode = row.workspace_mode
            name_snap = row.name
            row.state = "archived"
            row.updated_at = self.clock.now()
            session.add(row)
            session.commit()

        files_deleted = False
        if delete_files and mode == "owned":
            if is_path_inside_roots(root, self._allowed_roots()) and root.is_dir():
                shutil.rmtree(root)
                files_deleted = True

        self.audit.append(
            actor,
            "project.deleted",
            subject=project_id,
            detail={"name": name_snap, "delete_files": delete_files, "files_deleted": files_deleted},
        )
        if self.events:
            self.events.publish("project.deleted", {"id": project_id, "files_deleted": files_deleted})
        return {"id": project_id, "archived": True, "files_deleted": files_deleted}

    @staticmethod
    def _serialize(row: ProjectRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "root_path": row.root_path,
            "engine": row.engine,
            "engine_version": row.engine_version,
            "template_id": row.template_id,
            "workspace_mode": row.workspace_mode,
            "state": row.state,
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
            "last_opened_at": row.last_opened_at.isoformat() if row.last_opened_at else None,
            "notes": row.notes,
        }
