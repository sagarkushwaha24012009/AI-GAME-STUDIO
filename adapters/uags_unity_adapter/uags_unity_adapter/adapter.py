"""Unity 6 EngineAdapter implementation (Ch. 21, Ch. 24)."""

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

from uags_unity_adapter.batch import run_unity_batch
from uags_unity_adapter.detect import detect_unity, probe_unity
from uags_unity_adapter.project import inspect_unity_project, validate_unity_project


class UnityAdapter:
    engine = "unity"
    capabilities = frozenset({
        Capability.DETECT,
        Capability.INSPECT_PROJECT,
        Capability.VALIDATE_PROJECT,
        Capability.RUN_TESTS,
        Capability.BUILD,
    })

    async def detect(self, extra_paths: list[Path] | None = None) -> list[EngineInstallation]:
        return await detect_unity(extra_paths)

    async def probe(self, install: EngineInstallation) -> ProbeResult:
        return await probe_unity(install, [c.value for c in self.capabilities])

    async def inspect_project(self, project_root: Path) -> dict[str, Any]:
        return inspect_unity_project(project_root)

    async def validate_project(self, project_root: Path) -> list[ValidationIssue]:
        return validate_unity_project(project_root)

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
        if action not in {"run_tests", "build", "validate_bridge"}:
            return ActionResult(
                ok=False,
                engine="unity",
                action=action,
                exit_code=2,
                summary=f"Unsupported Unity action {action!r}",
                error_code="UAGS-ENG-002",
            )
        if install is None:
            found = await self.detect()
            if not found:
                return ActionResult(
                    ok=False,
                    engine="unity",
                    action=action,
                    exit_code=1,
                    summary="No Unity Editor installation detected",
                    error_code="UAGS-ENG-001",
                )
            install = found[0]
        return await run_unity_batch(
            install=install,
            action=action,
            project_root=project_root,
            params=params,
            cancel_token=cancel_token,
            log_cb=log_cb,
        )
