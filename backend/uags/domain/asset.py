"""Asset domain contracts: AssetKind, AssetState machine, and AssetManifest.

Layer: L4 pure domain (Ch. 24.1, Appendix B.2, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from uags.domain.errors import IllegalTransition

AssetKind = Literal[
    "concept",
    "texture",
    "mesh",
    "rigged",
    "animated",
    "audio",
    "video",
    "script",
    "doc",
    "data",
    "engine",
]

AssetState = Literal[
    "draft",
    "validated",
    "staged",
    "imported",
    "rejected",
    "superseded",
    "rolled_back",
    "approved_concept",
    "texture_source",
    "texture",
]

ASSET_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"validated", "rejected"},
    "rejected": {"draft", "validated"},
    "validated": {"staged", "rejected"},
    "staged": {"imported", "rolled_back", "rejected"},
    "imported": {"superseded", "rolled_back"},
    "superseded": set(),
    "rolled_back": {"staged"},
    "concept": {"approved_concept"},
    "approved_concept": {"texture_source"},
    "texture_source": {"texture"},
    "texture": {"validated", "staged"},
}


def assert_asset_transition(from_state: str, to_state: str) -> None:
    allowed = ASSET_TRANSITIONS.get(from_state)
    if allowed is None or to_state not in allowed:
        raise IllegalTransition("Asset", from_state, to_state)


@dataclass(frozen=True)
class AssetManifest:
    """Normative asset manifest payload (Ch. 24.2)."""

    manifest_version: int
    id: str
    name: str
    kind: AssetKind
    state: str
    rel_path: str
    sha256: str
    provenance: dict[str, Any]
    licence: dict[str, Any]
    technical: dict[str, Any]
    bytes: int = 0
    created_at: str = ""
    engine_targets: list[dict[str, Any]] = field(default_factory=list)
    validation: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)

    def has_known_licence(self) -> bool:
        lic_type = str(self.licence.get("type", "")).strip().lower()
        return bool(lic_type) and lic_type != "unknown"
