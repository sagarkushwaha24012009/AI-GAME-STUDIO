"""Tool domain contracts: ToolSpec, ToolResult, and static PermissionTier.

Layer: L4 pure domain (Ch. 19.1, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

PermissionTier = Literal["safe", "impactive", "restricted"]
ReviewState = Literal["draft", "in_review", "approved", "deprecated"]


@dataclass(frozen=True)
class ToolSpec:
    """Typed, versioned, permission-tiered tool definition (Ch. 19.1)."""

    name: str
    version: str
    title: str
    description: str
    tier: PermissionTier
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    timeout_s: int = 60
    max_output_bytes: int = 262_144
    side_effects: bool = False
    idempotent: bool = False
    requires_network: bool = False
    requires_engine: str | None = None
    review_state: ReviewState = "approved"
    tags: tuple[str, ...] = ()


@dataclass
class ToolResult:
    """Structured result returned by every tool invocation (FR-TOL-03)."""

    ok: bool
    error_code: str | None = None
    message: str = ""
    output: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    truncated: bool = False

    @classmethod
    def success(
        cls,
        output: dict[str, Any],
        duration_ms: float = 0.0,
        artifacts: list[dict[str, Any]] | None = None,
        truncated: bool = False,
    ) -> ToolResult:
        return cls(
            ok=True,
            output=output,
            artifacts=artifacts or [],
            metrics={"duration_ms": round(duration_ms, 2)},
            truncated=truncated,
        )

    @classmethod
    def failure(
        cls,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
        duration_ms: float = 0.0,
    ) -> ToolResult:
        return cls(
            ok=False,
            error_code=error_code,
            message=message,
            details=details or {},
            metrics={"duration_ms": round(duration_ms, 2)},
        )
