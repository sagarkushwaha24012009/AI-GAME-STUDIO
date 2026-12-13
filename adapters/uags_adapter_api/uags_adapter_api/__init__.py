"""Engine-neutral adapter contract (Ch. 24)."""

from uags_adapter_api.protocol import EngineAdapter
from uags_adapter_api.types import (
    ActionResult,
    Capability,
    EngineInstallation,
    ProbeResult,
    ValidationIssue,
    VerificationArtifact,
)

__all__ = [
    "ActionResult",
    "Capability",
    "EngineAdapter",
    "EngineInstallation",
    "ProbeResult",
    "ValidationIssue",
    "VerificationArtifact",
]
