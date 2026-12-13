"""Project template discovery, validation, and materialization (Ch. 34)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from sqlmodel import select

from uags.errors import AppError, ErrorCode
from uags.infra.db import Database
from uags.infra.fs import atomic_write_bytes, resolve_inside_root
from uags.infra.models import TemplateRow


class TemplateService:
    """Loads genre starter templates from disk and applies them safely inside project roots."""

    def __init__(self, templates_dir: Path, db: Database) -> None:
        self.templates_dir = templates_dir
        self.db = db

    def scan_and_sync(self) -> list[dict[str, Any]]:
        """Scan `templates_dir`, validate each manifest, and upsert `TemplateRow` records."""
        results: list[dict[str, Any]] = []
        if not self.templates_dir.is_dir():
            return results

        entries: list[tuple[str, dict[str, Any], bool]] = []
        for child in sorted(self.templates_dir.iterdir()):
            if not child.is_dir():
                continue
            manifest_file = child / "template.yaml"
            if not manifest_file.is_file():
                continue
            try:
                manifest = yaml.safe_load(manifest_file.read_text(encoding="utf-8")) or {}
                valid = isinstance(manifest, dict) and bool(manifest.get("id")) and bool(manifest.get("name"))
                tid = str(manifest.get("id") or child.name)
                if not isinstance(manifest, dict):
                    manifest = {"id": tid, "name": child.name}
                folders_file = child / "folders.yaml"
                if folders_file.is_file():
                    folders_data = yaml.safe_load(folders_file.read_text(encoding="utf-8")) or {}
                    manifest["folders"] = folders_data.get("folders", [])
                    manifest["starter_files"] = folders_data.get("starter_files", {})
                tasks_file = child / "tasks.yaml"
                if tasks_file.is_file():
                    tasks_data = yaml.safe_load(tasks_file.read_text(encoding="utf-8")) or {}
                    manifest["tasks"] = tasks_data.get("tasks", [])
                wf_dir = child / "workflows"
                if wf_dir.is_dir():
                    manifest["workflows"] = [p.name for p in sorted(wf_dir.glob("*.yaml"))]
                entries.append((tid, manifest, valid))
            except Exception as exc:
                entries.append((child.name, {"id": child.name, "name": child.name, "error": str(exc)}, False))

        with self.db.write_session() as session:
            for tid, manifest, valid in entries:
                existing = session.get(TemplateRow, tid)
                row = existing or TemplateRow(id=tid, name=str(manifest.get("name", tid)))
                row.name = str(manifest.get("name", tid))
                row.genres_json = json.dumps(manifest.get("genres", []), ensure_ascii=False)
                row.engines_json = json.dumps(manifest.get("engines", []), ensure_ascii=False)
                row.manifest_json = json.dumps(manifest, ensure_ascii=False)
                row.valid = valid
                session.add(row)
            session.commit()

        for tid, manifest, valid in entries:
            results.append(self._format_entry(tid, manifest, valid))
        return results

    def list_templates(self) -> list[dict[str, Any]]:
        if not self.scan_and_sync():
            with self.db.read_session() as session:
                rows = session.exec(select(TemplateRow)).all()
                return [
                    self._format_entry(r.id, json.loads(r.manifest_json or "{}"), r.valid)
                    for r in rows
                ]
        with self.db.read_session() as session:
            rows = session.exec(select(TemplateRow)).all()
            return [
                self._format_entry(r.id, json.loads(r.manifest_json or "{}"), r.valid)
                for r in rows
            ]

    def get_template(self, template_id: str) -> dict[str, Any]:
        for item in self.list_templates():
            if item["id"] == template_id:
                return item
        raise AppError(ErrorCode.GEN_004, f"Template {template_id!r} not found")

    def apply_template(self, template_id: str, project_root: Path) -> list[str]:
        """Materialize folders and starter files from a validated template inside `project_root`."""
        tpl_dir = self.templates_dir / template_id
        tpl = self.get_template(template_id)
        if not tpl.get("valid", False):
            raise AppError(ErrorCode.GEN_003, f"Template {template_id!r} failed validation")

        created_paths: list[str] = []
        manifest = tpl["manifest"]
        for rel_folder in manifest.get("folders", []):
            target = resolve_inside_root(project_root, str(rel_folder))
            target.mkdir(parents=True, exist_ok=True)
            created_paths.append(str(rel_folder))

        for rel_file, content in (manifest.get("starter_files") or {}).items():
            target = resolve_inside_root(project_root, str(rel_file))
            if not target.exists():
                atomic_write_bytes(target, str(content).encode("utf-8"))
                created_paths.append(str(rel_file))

        # Copy template workflows into `.uags/workflows/`
        wf_src_dir = tpl_dir / "workflows"
        if wf_src_dir.is_dir():
            for wf_file in sorted(wf_src_dir.glob("*.yaml")):
                dst = resolve_inside_root(project_root, f".uags/workflows/{wf_file.name}")
                if not dst.exists():
                    atomic_write_bytes(dst, wf_file.read_bytes())
                    created_paths.append(f".uags/workflows/{wf_file.name}")

        # Copy tasks seed
        tasks = manifest.get("tasks") or []
        if tasks:
            dst_tasks = resolve_inside_root(project_root, ".uags/tasks.yaml")
            if not dst_tasks.exists():
                atomic_write_bytes(
                    dst_tasks,
                    yaml.safe_dump({"tasks": tasks}, sort_keys=False).encode("utf-8"),
                )
                created_paths.append(".uags/tasks.yaml")

        return created_paths

    @staticmethod
    def _format_entry(tid: str, manifest: dict[str, Any], valid: bool) -> dict[str, Any]:
        return {
            "id": tid,
            "name": str(manifest.get("name", tid)),
            "description": str(manifest.get("description", "")),
            "version": str(manifest.get("version", "1.0.0")),
            "genres": manifest.get("genres", []),
            "engines": manifest.get("engines", []),
            "tags": manifest.get("tags", []),
            "valid": valid,
            "manifest": manifest,
        }
