"""Project domain entity and workspace-root invariants.

Layer: L4 pure domain (Ch. 7.2, Ch. 8.4.1, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from uags.domain.errors import InvariantViolation

EngineKind = Literal["unity", "blender", "godot", "none"]
WorkspaceMode = Literal["owned", "linked"]
ProjectState = Literal["active", "archived", "missing"]


def is_path_inside_roots(candidate: Path, roots: list[Path]) -> bool:
    """Pure check whether resolved candidate path lies inside at least one workspace root."""
    cand_resolved = candidate.resolve(strict=False)
    cand_str = str(cand_resolved).lower()
    for root in roots:
        root_resolved = root.resolve(strict=False)
        root_str = str(root_resolved).lower()
        if cand_str == root_str or cand_str.startswith(root_str.rstrip("\\/") + "\\") or cand_str.startswith(root_str.rstrip("\\/") + "/"):
            return True
    return False


@dataclass(frozen=True)
class ProjectEntity:
    """Domain representation of a registered game project."""

    id: str
    name: str
    root_path: str
    engine: EngineKind
    created_at: datetime
    updated_at: datetime
    engine_version: str | None = None
    template_id: str | None = None
    workspace_mode: WorkspaceMode = "owned"
    state: ProjectState = "active"
    last_opened_at: datetime | None = None
    notes: str | None = None
    protected_regions: tuple[dict, ...] = field(default_factory=tuple)

    def validate_name(self) -> None:
        if not self.name or len(self.name.strip()) == 0 or len(self.name) > 120:
            raise InvariantViolation("Project name must be 1..120 characters.")
