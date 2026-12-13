"""Blender EngineAdapter implementation (Ch. 22, Ch. 24)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from uags_adapter_api.types import (
    ActionResult,
    Capability,
    EngineInstallation,
    ProbeResult,
    ValidationIssue,
)

from uags_blender_adapter.detect import detect_blender, probe_blender
from uags_blender_adapter.runner import run_blender_action


class BlenderAdapter:
    engine = "blender"
    capabilities = frozenset({
        Capability.DETECT,
        Capability.INSPECT_PROJECT,
        Capability.VALIDATE_PROJECT,
        Capability.SCENE_INSPECT,
        Capability.VALIDATE_MESH,
        Capability.EXPORT_GLTF,
        Capability.RENDER_PREVIEW,
    })

    async def detect(self, extra_paths: list[Path] | None = None) -> list[EngineInstallation]:
        return await detect_blender(extra_paths)

    async def probe(self, install: EngineInstallation) -> ProbeResult:
        return await probe_blender(install, [c.value for c in self.capabilities])

    async def inspect_project(self, project_root: Path) -> dict[str, Any]:
        blend_files = sorted(
            str(p.relative_to(project_root)).replace("\\", "/")
            for p in project_root.rglob("*.blend")
        )
        return {
            "engine": "blender",
            "blend_files": blend_files[:100],
            "count": len(blend_files),
        }

    async def validate_project(self, project_root: Path) -> list[ValidationIssue]:
        blends = list(project_root.rglob("*.blend"))
        if not blends:
            return [
                ValidationIssue(
                    code="BLENDER-001",
                    severity="warning",
                    message="No .blend source files found inside project",
                )
            ]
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
        if install is None:
            found = await self.detect()
            if not found:
                return ActionResult(
                    ok=False,
                    engine="blender",
                    action=action,
                    exit_code=1,
                    summary="No Blender installation detected",
                    error_code="UAGS-ENG-001",
                )
            install = found[0]
        return await run_blender_action(
            install=install,
            action=action,
            project_root=project_root,
            params=params,
            cancel_token=cancel_token,
            log_cb=log_cb,
        )
