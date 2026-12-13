"""Protocol interface implemented by all engine adapters (Ch. 24)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from uags_adapter_api.types import (
    ActionResult,
    Capability,
    EngineInstallation,
    ProbeResult,
    ValidationIssue,
)


@runtime_checkable
class EngineAdapter(Protocol):
    engine: str
    capabilities: frozenset[Capability]

    async def detect(self, extra_paths: list[Path] | None = None) -> list[EngineInstallation]: ...
    async def probe(self, install: EngineInstallation) -> ProbeResult: ...
    async def inspect_project(self, project_root: Path) -> dict[str, Any]: ...
    async def validate_project(self, project_root: Path) -> list[ValidationIssue]: ...
    async def run_action(
        self,
        *,
        action: str,
        project_root: Path,
        params: dict[str, Any],
        install: EngineInstallation | None = None,
        cancel_token: Any = None,
        log_cb: Callable[[str, str], None] | None = None,
    ) -> ActionResult: ...
