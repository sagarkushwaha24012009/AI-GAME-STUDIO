"""Shared types for UAGS engine and DCC adapters (Ch. 24)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class Capability(StrEnum):
    DETECT = "detect"
    INSPECT_PROJECT = "inspect_project"
    VALIDATE_PROJECT = "validate_project"
    RUN_TESTS = "run_tests"
    BUILD = "build"
    SCENE_INSPECT = "scene_inspect"
    VALIDATE_MESH = "validate_mesh"
    EXPORT_GLTF = "export_gltf"
    RENDER_PREVIEW = "render_preview"


@dataclass(frozen=True, slots=True)
class EngineInstallation:
    engine: str
    version: str
    exe_path: Path
    source: str = "scan"


@dataclass(frozen=True, slots=True)
class ProbeResult:
    ok: bool
    engine: str
    version: str
    detail: str
    capabilities: list[str] = field(default_factory=list)
    unsupported: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class VerificationArtifact:
    path: str
    bytes: int
    sha256: str


@dataclass(slots=True)
class ActionResult:
    ok: bool
    engine: str
    action: str
    exit_code: int
    summary: str
    result_data: dict[str, Any] = field(default_factory=dict)
    artifacts: list[VerificationArtifact] = field(default_factory=list)
    log_path: str | None = None
    error_code: str | None = None
