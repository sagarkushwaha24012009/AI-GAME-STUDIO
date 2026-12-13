"""Engine adapter discovery, probing, persistence, and job execution bridge (Ch. 21-24)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlmodel import select
from uags_adapter_api.protocol import EngineAdapter
from uags_adapter_api.types import ActionResult, EngineInstallation
from uags_blender_adapter import BlenderAdapter
from uags_godot_adapter import GodotAdapter
from uags_unity_adapter import UnityAdapter

from uags.clock import Clock, default_clock
from uags.config import Settings
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.models import EngineInstallationRow
from uags.services.jobs.runner import JobContext
from uags.services.permissions.audit import AuditService
from uags.services.projects.service import ProjectService


class AdapterRegistry:
    """Holds all engine adapters and manages installation discovery & probing."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        projects: ProjectService,
        audit: AuditService,
        clock: Clock | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.projects = projects
        self.audit = audit
        self.clock = clock or default_clock
        self._adapters: dict[str, EngineAdapter] = {
            "unity": UnityAdapter(),
            "blender": BlenderAdapter(),
            "godot": GodotAdapter(),
        }

    def list_adapters(self) -> list[dict[str, Any]]:
        return [
            {
                "engine": eng,
                "capabilities": sorted(c.value for c in adapter.capabilities),
            }
            for eng, adapter in sorted(self._adapters.items())
        ]

    def get(self, engine: str) -> EngineAdapter:
        adapter = self._adapters.get(engine)
        if adapter is None:
            raise AppError(ErrorCode.ENG_002, f"No adapter registered for engine {engine!r}")
        return adapter

    async def detect_all(self) -> list[dict[str, Any]]:
        discovered: list[dict[str, Any]] = []
        extra_map = {
            "unity": [Path(p) for p in self.settings.engines.unity_scan_paths],
            "blender": [Path(p) for p in self.settings.engines.blender_scan_paths],
            "godot": [],
        }
        for eng, adapter in self._adapters.items():
            installs = await adapter.detect(extra_map.get(eng, []))
            for inst in installs:
                probe = await adapter.probe(inst)
                row = self._upsert_install(inst, probe)
                discovered.append(self._serialize(row))
        self.audit.append("system", "engines.scanned", detail={"found": len(discovered)})
        return discovered

    async def register_manual_path(self, engine: str, exe_path: str) -> dict[str, Any]:
        adapter = self.get(engine)
        path = Path(exe_path).resolve()
        inst = EngineInstallation(engine=engine, version="manual", exe_path=path, source="manual")
        probe = await adapter.probe(inst)
        inst_verified = EngineInstallation(engine=engine, version=probe.version, exe_path=path, source="manual")
        row = self._upsert_install(inst_verified, probe)
        self.audit.append("user", "engine.registered", subject=row.id, detail={"engine": engine, "ok": probe.ok})
        return self._serialize(row)

    def list_installations(self) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            rows = session.exec(select(EngineInstallationRow)).all()
        return [self._serialize(r) for r in rows]

    async def inspect_project(self, project_id: str) -> dict[str, Any]:
        proj = self.projects.get_project(project_id)
        root = self.projects.get_project_root(project_id)
        eng = proj["engine"]
        if eng == "agnostic":
            return {"engine": "agnostic", "issues": [], "info": {"valid_project": True}}
        adapter = self.get(eng)
        info = await adapter.inspect_project(root)
        issues = await adapter.validate_project(root)
        return {
            "engine": eng,
            "info": info,
            "issues": [
                {"code": i.code, "severity": i.severity, "message": i.message, "path": i.path}
                for i in issues
            ],
        }

    async def run_engine_job(self, ctx: JobContext) -> dict[str, Any]:
        engine = str(ctx.params.get("engine") or "")
        action = str(ctx.params.get("action") or "")
        project_id = ctx.project_id or str(ctx.params.get("project_id") or "")
        if not engine or not action or not project_id:
            raise AppError(ErrorCode.GEN_003, "engine, action, and project_id are required")

        adapter = self.get(engine)
        root = self.projects.get_project_root(project_id)

        install: EngineInstallation | None = None
        install_id = ctx.params.get("installation_id")
        with self.db.read_session() as session:
            row = (
                session.get(EngineInstallationRow, install_id)
                if install_id
                else session.exec(
                    select(EngineInstallationRow).where(EngineInstallationRow.engine == engine)
                ).first()
            )
            if row is not None:
                install = EngineInstallation(
                    engine=row.engine,
                    version=row.version,
                    exe_path=Path(row.exe_path_abs),
                    source="db",
                )

        res: ActionResult = await adapter.run_action(
            action=action,
            project_root=root,
            params=ctx.params,
            install=install,
            cancel_token=ctx.cancel_token,
            log_cb=lambda lvl, line: ctx.log(lvl, line, "stdout"),
        )
        if not res.ok:
            raise AppError(
                ErrorCode.ENG_003,
                res.summary,
                details={
                    "engine": res.engine,
                    "action": res.action,
                    "exit_code": res.exit_code,
                    "adapter_error": res.error_code,
                    "result": res.result_data,
                },
            )
        return {
            "ok": True,
            "engine": res.engine,
            "action": res.action,
            "summary": res.summary,
            "artifacts": [
                {"path": a.path, "bytes": a.bytes, "sha256": a.sha256} for a in res.artifacts
            ],
            "result": res.result_data,
        }

    def _upsert_install(self, inst: EngineInstallation, probe: Any) -> EngineInstallationRow:
        now = self.clock.now()
        with self.db.write_session() as session:
            existing = session.exec(
                select(EngineInstallationRow).where(
                    EngineInstallationRow.engine == inst.engine,
                    EngineInstallationRow.exe_path_abs == str(inst.exe_path),
                )
            ).first()
            row = existing or EngineInstallationRow(
                id=new_uuid(),
                engine=inst.engine,
                version=probe.version or inst.version,
                exe_path_abs=str(inst.exe_path),
            )
            row.version = probe.version or inst.version
            row.probe_status = "ready" if probe.ok else "unavailable"
            row.probe_detail = probe.detail[:1000]
            row.capabilities_json = json.dumps(probe.capabilities)
            row.unsupported_json = json.dumps(probe.unsupported)
            row.last_probed_at = now
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    @staticmethod
    def _serialize(row: EngineInstallationRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "engine": row.engine,
            "version": row.version,
            "exe_path_abs": row.exe_path_abs,
            "probe_status": row.probe_status,
            "probe_detail": row.probe_detail,
            "capabilities": json.loads(row.capabilities_json or "[]"),
            "unsupported": json.loads(row.unsupported_json or "{}"),
            "last_probed_at": row.last_probed_at.isoformat() if row.last_probed_at else None,
        }
