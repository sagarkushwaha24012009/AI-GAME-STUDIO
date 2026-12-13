"""Agent domain entities, budgets, claims, and role definitions.

Layer: L4 pure domain (Ch. 14.2, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class Budget:
    """Mandatory execution budget for a single agent run."""

    max_input_tokens: int = 12_000
    max_output_tokens: int = 4_000
    wall_clock_minutes: int = 15
    max_tool_calls: int = 30
    max_cost_usd: float | None = None


@dataclass(frozen=True)
class AgentRole:
    """Declarative specialist role specification loaded from YAML."""

    id: str
    title: str
    purpose: str
    grants: tuple[str, ...]
    prompt_version: int
    prompt_text: str
    default_budget: Budget = field(default_factory=Budget)
    expected_output: str = "json"
    enabled: bool = True


@dataclass(frozen=True)
class Claim:
    """An agent statement about a file/build/test, verified or unverified."""

    kind: str
    target: str
    statement: str
    verified: bool
    evidence_tool_call_id: str | None = None


@dataclass(frozen=True)
class AgentTask:
    """Bounded invocation input for an agent run (Ch. 14.2)."""

    role_id: str
    objective: str
    inputs: dict[str, Any] = field(default_factory=dict)
    tool_grants: tuple[str, ...] = ()
    budget: Budget = field(default_factory=Budget)
    expected_output: str = "free_text"


@dataclass
class AgentResult:
    """Structured result returned by an agent run (Ch. 14.2)."""

    run_id: str
    status: Literal["succeeded", "failed", "cancelled", "budget_exhausted"]
    output: dict[str, Any] | str
    claims: list[Claim] = field(default_factory=list)
    unverified_claims: list[Claim] = field(default_factory=list)
    tool_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    wall_clock_s: float = 0.0
    findings: list[dict[str, Any]] = field(default_factory=list)
    context_snapshot_sha256: str | None = None
