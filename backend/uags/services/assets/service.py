"""Asset manifest tracking, commercial licence verification, and staged import/rollback (Ch. 27)."""

from __future__ import annotations

import json
import mimetypes
import shutil
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.domain.asset import ASSET_TRANSITIONS, assert_asset_transition
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.fs import atomic_write_bytes, resolve_inside_root, sha256_bytes
from uags.infra.models import AssetLicenceRow, AssetRow, AssetVersionRow, ImportBatchRow
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService
from uags.services.projects.service import ProjectService

_ALLOWED_ASSET_KINDS = {
    "concept", "texture", "mesh", "rigged", "animated",
    "audio", "video", "script", "doc", "data", "engine",
}


class AssetService:
    """Manages asset manifests, licence gates, and staging/commit/rollback."""

    def __init__(
        self,
        db: Database,
        projects: ProjectService,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.projects = projects
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock

    def list_assets(self, project_id: str, kind: str | None = None) -> list[dict[str, Any]]:
        self.projects.get_project(project_id)
        with self.db.read_session() as session:
            stmt = select(AssetRow).where(AssetRow.project_id == project_id).order_by(desc(AssetRow.updated_at))
            if kind:
                stmt = stmt.where(AssetRow.kind == kind)
            rows = session.exec(stmt).all()
            licences: dict[str, AssetLicenceRow] = {}
            for r in rows:
                if r.licence_id and r.licence_id not in licences:
                    lic = session.get(AssetLicenceRow, r.licence_id)
                    if lic:
                        licences[r.licence_id] = lic
        return [self._serialize_asset(r, licences.get(r.licence_id or "")) for r in rows]

    def register_asset(
        self,
        project_id: str,
        *,
        kind: str,
        name: str,
        rel_path: str,
        manifest: dict[str, Any] | None = None,
        licence: dict[str, Any] | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        if kind not in _ALLOWED_ASSET_KINDS:
            raise AppError(ErrorCode.GEN_003, f"Unsupported asset kind {kind!r}")
        root = self.projects.get_project_root(project_id)
        abs_path = resolve_inside_root(root, rel_path)
        if not abs_path.is_file():
            raise AppError(ErrorCode.FS_002, f"Asset file {rel_path!r} does not exist inside project")

        data = abs_path.read_bytes()
        digest = sha256_bytes(data)
        mime, _ = mimetypes.guess_type(abs_path.name)
        now = self.clock.now()

        licence_row: AssetLicenceRow | None = None
        if licence:
            licence_row = AssetLicenceRow(
                id=new_uuid(),
                licence_type=str(licence.get("licence_type", "unknown")),
                commercial_use=str(licence.get("commercial_use", "unknown")),
                attribution_required=licence.get("attribution_required"),
                source=licence.get("source"),
                evidence=licence.get("evidence"),
                reviewed_by=actor if licence.get("commercial_use") != "unknown" else None,
                reviewed_at=now if licence.get("commercial_use") != "unknown" else None,
            )

        asset = AssetRow(
            id=new_uuid(),
            project_id=project_id,
            kind=kind,
            state="draft",
            name=name.strip(),
            rel_path=rel_path,
            sha256=digest,
            bytes=len(data),
            mime=mime or "application/octet-stream",
            manifest_json=json.dumps(manifest or {}, ensure_ascii=False),
            licence_id=licence_row.id if licence_row else None,
            created_at=now,
            updated_at=now,
        )
        ver = AssetVersionRow(
            id=new_uuid(),
            asset_id=asset.id,
            version=1,
            sha256=digest,
            rel_path=rel_path,
            reason="initial_register",
            manifest_json=asset.manifest_json,
            created_at=now,
        )

        with self.db.write_session() as session:
            if licence_row is not None:
                session.add(licence_row)
            session.add(asset)
            session.add(ver)
            session.commit()
            session.refresh(asset)

        self.audit.append(actor, "asset.registered", subject=asset.id, detail={"rel_path": rel_path, "sha256": digest})
        return self._serialize_asset(asset, licence_row)

    def transition_state(
        self,
        asset_id: str,
        target_state: str,
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        if target_state not in ASSET_TRANSITIONS:
            raise AppError(ErrorCode.GEN_003, f"Unknown asset state {target_state!r}")
        with self.db.write_session() as session:
            asset = session.get(AssetRow, asset_id)
            if asset is None:
                raise AppError(ErrorCode.GEN_004, f"Asset {asset_id!r} not found")
            assert_asset_transition(asset.state, target_state)
            lic = session.get(AssetLicenceRow, asset.licence_id) if asset.licence_id else None
            # Ch. 27 Rule: commercial_use == unknown cannot pass import/release gate
            if target_state in {"staged", "imported"}:
                if lic is None or lic.commercial_use in {"unknown", "disallowed"}:
                    raise AppError(
                        ErrorCode.AST_002,
                        "Asset cannot be staged/imported without verified commercial-use licence",
                        details={"commercial_use": lic.commercial_use if lic else "missing"},
                    )
            asset.state = target_state
            asset.updated_at = self.clock.now()
            session.add(asset)
            session.commit()
            session.refresh(asset)

        self.audit.append(actor, "asset.state_changed", subject=asset_id, detail={"state": target_state})
        return self._serialize_asset(asset, lic)

    def stage_import(
        self,
        project_id: str,
        files: list[tuple[str, bytes]],
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Write uploaded/generated files to `.uags/staging/<batch_id>/` before committing."""
        if not files:
            raise AppError(ErrorCode.GEN_003, "No files provided to stage")
        root = self.projects.get_project_root(project_id)
        batch_id = new_uuid()
        staging_rel = f".uags/staging/{batch_id}"
        plan: list[dict[str, Any]] = []
        for dest_rel, payload in files:
            staged_target = resolve_inside_root(root, f"{staging_rel}/{dest_rel}")
            atomic_write_bytes(staged_target, payload)
            plan.append(
                {
                    "staged_rel": f"{staging_rel}/{dest_rel}",
                    "dest_rel": dest_rel,
                    "bytes": len(payload),
                    "sha256": sha256_bytes(payload),
                }
            )

        batch = ImportBatchRow(
            id=batch_id,
            project_id=project_id,
            state="staged",
            staging_rel_path=staging_rel,
            plan_json=json.dumps(plan, ensure_ascii=False),
            created_at=self.clock.now(),
        )
        with self.db.write_session() as session:
            session.add(batch)
            session.commit()
            session.refresh(batch)

        self.audit.append(actor, "asset.import_staged", subject=batch_id, detail={"file_count": len(plan)})
        return {
            "id": batch.id,
            "project_id": project_id,
            "state": batch.state,
            "staging_rel_path": batch.staging_rel_path,
            "plan": plan,
        }

    def commit_import(self, batch_id: str, *, actor: str = "user") -> dict[str, Any]:
        with self.db.read_session() as session:
            batch = session.get(ImportBatchRow, batch_id)
            if batch is None:
                raise AppError(ErrorCode.GEN_004, f"Import batch {batch_id!r} not found")
            if batch.state != "staged":
                raise AppError(ErrorCode.GEN_002, f"Import batch is in state {batch.state!r}")
            project_id = batch.project_id
            plan = json.loads(batch.plan_json or "[]")

        root = self.projects.get_project_root(project_id)
        for item in plan:
            src = resolve_inside_root(root, item["staged_rel"])
            dst = resolve_inside_root(root, item["dest_rel"])
            atomic_write_bytes(dst, src.read_bytes())

        with self.db.write_session() as session:
            row = session.get(ImportBatchRow, batch_id)
            assert row is not None
            row.state = "committed"
            session.add(row)
            session.commit()

        self.audit.append(actor, "asset.import_committed", subject=batch_id, detail={"files": len(plan)})
        return {"id": batch_id, "state": "committed", "files": len(plan)}

    def rollback_import(self, batch_id: str, *, actor: str = "user") -> dict[str, Any]:
        with self.db.read_session() as session:
            batch = session.get(ImportBatchRow, batch_id)
            if batch is None:
                raise AppError(ErrorCode.GEN_004, f"Import batch {batch_id!r} not found")
            project_id = batch.project_id
            staging_rel = batch.staging_rel_path
            plan = json.loads(batch.plan_json or "[]")
            state = batch.state

        root = self.projects.get_project_root(project_id)
        if state == "committed":
            for item in plan:
                dst = resolve_inside_root(root, item["dest_rel"])
                if dst.is_file():
                    dst.unlink()
        staging_dir = resolve_inside_root(root, staging_rel)
        if staging_dir.is_dir():
            shutil.rmtree(staging_dir)

        with self.db.write_session() as session:
            row = session.get(ImportBatchRow, batch_id)
            assert row is not None
            row.state = "rolled_back"
            session.add(row)
            session.commit()

        self.audit.append(actor, "asset.import_rolled_back", subject=batch_id)
        return {"id": batch_id, "state": "rolled_back"}

    @staticmethod
    def _serialize_asset(row: AssetRow, lic: AssetLicenceRow | None) -> dict[str, Any]:
        return {
            "id": row.id,
            "project_id": row.project_id,
            "kind": row.kind,
            "state": row.state,
            "name": row.name,
            "rel_path": row.rel_path,
            "sha256": row.sha256,
            "bytes": row.bytes,
            "mime": row.mime,
            "manifest": json.loads(row.manifest_json or "{}"),
            "licence": {
                "id": lic.id,
                "licence_type": lic.licence_type,
                "commercial_use": lic.commercial_use,
                "attribution_required": lic.attribution_required,
                "source": lic.source,
            }
            if lic
            else None,
            "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat(),
        }
