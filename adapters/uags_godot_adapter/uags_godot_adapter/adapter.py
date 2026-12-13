"""Godot 4 adapter supporting detection, project.godot inspection, and headless validation."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from uags.infra.proc import run_process
from uags_adapter_api.types import (
    ActionResult,
    Capability,
    EngineInstallation,
    ProbeResult,
    ValidationIssue,
)


class GodotAdapter:
    engine = "godot"
    capabilities = frozenset({
        Capability.DETECT,
        Capability.INSPECT_PROJECT,
        Capability.VALIDATE_PROJECT,
        Capability.RUN_TESTS,
    })

    async def detect(self, extra_paths: list[Path] | None = None) -> list[EngineInstallation]:
        candidates: list[Path] = []
        env_bin = os.environ.get("GODOT_PATH")
        if env_bin:
            candidates.append(Path(env_bin))
        which = shutil.which("godot") or shutil.which("godot4")
        if which:
            candidates.append(Path(which))
        for p in extra_paths or []:
            candidates.append(p)

        seen: set[str] = set()
        installs: list[EngineInstallation] = []
        for cand in candidates:
            if cand.is_file():
                key = str(cand.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                installs.append(EngineInstallation(engine="godot", version="4.x", exe_path=cand.resolve(), source="path"))
        return installs

    async def probe(self, install: EngineInstallation) -> ProbeResult:
        if not install.exe_path.is_file():
            return ProbeResult(ok=False, engine="godot", version=install.version, detail="Godot binary missing")
        res = await run_process([str(install.exe_path), "--version"], cwd=install.exe_path.parent, timeout_s=15)
        if res.exit_code != 0:
            return ProbeResult(ok=False, engine="godot", version=install.version, detail=res.stderr or "Probe failed")
        ver = res.stdout.strip().splitlines()[0] if res.stdout.strip() else install.version
        return ProbeResult(
            ok=True,
            engine="godot",
            version=ver,
            detail="Godot headless CLI responsive",
            capabilities=[c.value for c in self.capabilities],
        )

    async def inspect_project(self, project_root: Path) -> dict[str, Any]:
        cfg = project_root / "project.godot"
        if not cfg.is_file():
            return {"engine": "godot", "valid_project": False, "reason": "Missing project.godot"}
        text = cfg.read_text(encoding="utf-8", errors="replace")
        name = None
        for line in text.splitlines():
            if line.startswith("config/name="):
                name = line.split("=", 1)[1].strip().strip('"')
                break
        return {"engine": "godot", "valid_project": True, "project_name": name}

    async def validate_project(self, project_root: Path) -> list[ValidationIssue]:
        if not (project_root / "project.godot").is_file():
            return [ValidationIssue(code="GODOT-001", severity="error", message="Missing project.godot", path="project.godot")]
        return []

    async def run_action(
        self,
        *,
        action: str,
        project_root: Path,
        params: dict[str, Any],
        install: EngineInstallation | None = None,
        cancel_token: Any = None,
        log_cb: Callable[[str, str], None] | None = None,
    ) -> ActionResult:
        if action not in {"run_tests", "validate"}:
            return ActionResult(
                ok=False,
                engine="godot",
                action=action,
                exit_code=2,
                summary=f"Unsupported Godot action {action!r}",
                error_code="UAGS-ENG-002",
            )
        if install is None or not install.exe_path.is_file():
            return ActionResult(
                ok=False,
                engine="godot",
                action=action,
                exit_code=1,
                summary="Godot executable is not installed or configured",
                error_code="UAGS-ENG-001",
            )
        res = await run_process(
            [str(install.exe_path), "--headless", "--path", str(project_root), "--quit"],
            cwd=project_root,
            timeout_s=120,
            cancel_token=cancel_token,
        )
        return ActionResult(
            ok=(res.exit_code == 0),
            engine="godot",
            action=action,
            exit_code=res.exit_code,
            summary="Godot headless check completed" if res.exit_code == 0 else "Godot headless check failed",
            error_code=None if res.exit_code == 0 else "UAGS-ENG-003",
        )
