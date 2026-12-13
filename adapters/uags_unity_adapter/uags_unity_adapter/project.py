"""Unity project structure inspection and manifest validation (Ch. 21.2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from uags_adapter_api.types import ValidationIssue

_EDITOR_VER_RE = re.compile(r"^m_EditorVersion:\s*(\S+)", re.MULTILINE)


def inspect_unity_project(project_root: Path) -> dict[str, Any]:
    ver_file = project_root / "ProjectSettings" / "ProjectVersion.txt"
    manifest_file = project_root / "Packages" / "manifest.json"
    assets_dir = project_root / "Assets"

    editor_version = None
    if ver_file.is_file():
        m = _EDITOR_VER_RE.search(ver_file.read_text(encoding="utf-8", errors="replace"))
        if m:
            editor_version = m.group(1)

    dependencies: dict[str, str] = {}
    if manifest_file.is_file():
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
            dependencies = dict(data.get("dependencies") or {})
        except json.JSONDecodeError:
            dependencies = {}

    bridge_installed = "com.uags.bridge" in dependencies
    return {
        "engine": "unity",
        "valid_project": ver_file.is_file() and assets_dir.is_dir(),
        "editor_version": editor_version,
        "package_count": len(dependencies),
        "bridge_installed": bridge_installed,
        "has_assets_dir": assets_dir.is_dir(),
    }


def validate_unity_project(project_root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not (project_root / "ProjectSettings" / "ProjectVersion.txt").is_file():
        issues.append(
            ValidationIssue(
                code="UNITY-001",
                severity="error",
                message="Missing ProjectSettings/ProjectVersion.txt",
                path="ProjectSettings/ProjectVersion.txt",
            )
        )
    if not (project_root / "Assets").is_dir():
        issues.append(
            ValidationIssue(
                code="UNITY-002",
                severity="error",
                message="Missing Assets/ directory",
                path="Assets",
            )
        )
    manifest = project_root / "Packages" / "manifest.json"
    if manifest.is_file():
        try:
            json.loads(manifest.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(
                ValidationIssue(
                    code="UNITY-003",
                    severity="error",
                    message=f"Invalid Packages/manifest.json: {exc}",
                    path="Packages/manifest.json",
                )
            )
    else:
        issues.append(
            ValidationIssue(
                code="UNITY-004",
                severity="warning",
                message="Missing Packages/manifest.json",
                path="Packages/manifest.json",
            )
        )
    return issues
