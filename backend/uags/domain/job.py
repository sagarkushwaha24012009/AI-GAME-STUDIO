"""Job domain entities, state machine, and transition validation.

Layer: L4 pure domain (Ch. 13.2, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from uags.domain.errors import IllegalTransition

JobState = Literal[
    "queued",
    "queued_for_memory",
    "running",
    "awaiting_approval",
    "blocked_by_human",
    "interrupted",
    "succeeded",
    "failed",
    "cancelled",
]

JobClass = Literal["heavy", "light"]

JOB_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"running", "queued_for_memory", "awaiting_approval", "cancelled", "failed"},
    "queued_for_memory": {"queued", "cancelled", "failed"},
    "running": {
        "succeeded",
        "failed",
        "cancelled",
        "awaiting_approval",
        "interrupted",
    },
    "awaiting_approval": {"running", "blocked_by_human", "cancelled", "interrupted"},
    "blocked_by_human": set(),
    "interrupted": {"running", "failed", "cancelled"},
    "succeeded": set(),
    "failed": set(),
    "cancelled": set(),
}

TERMINAL_JOB_STATES = {"succeeded", "failed", "cancelled", "blocked_by_human"}


def assert_job_transition(from_state: str, to_state: str) -> None:
    """Validate a job state transition against the normative transition table."""
    allowed = JOB_TRANSITIONS.get(from_state)
    if allowed is None or to_state not in allowed:
        raise IllegalTransition("Job", from_state, to_state)


@dataclass(frozen=True)
class JobSpec:
    """Registered handler specification for a job type (Ch. 13.4)."""

    name: str
    job_class: JobClass
    default_timeout_s: int
    estimated_peak_mb: int
    idempotent: bool
    steps: tuple[str, ...] = ()
    success_predicate: str = "exit_code_zero"


@dataclass
class JobResult:
    """Structured outcome produced by a job handler."""

    status: Literal["succeeded", "failed", "cancelled", "blocked_by_human"]
    error_code: str | None = None
    error_message: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    partial: bool = False
    touched_files: list[str] = field(default_factory=list)

    @classmethod
    def ok(
        cls,
        artifacts: list[dict[str, Any]] | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> JobResult:
        return cls(status="succeeded", artifacts=artifacts or [], metrics=metrics or {})

    @classmethod
    def fail(
        cls,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
        artifacts: list[dict[str, Any]] | None = None,
    ) -> JobResult:
        return cls(
            status="failed",
            error_code=error_code,
            error_message=message,
            details=details or {},
            artifacts=artifacts or [],
            partial=bool(artifacts),
        )

    @classmethod
    def cancelled(
        cls,
        touched_files: list[str] | None = None,
        artifacts: list[dict[str, Any]] | None = None,
    ) -> JobResult:
        return cls(
            status="cancelled",
            partial=True,
            touched_files=touched_files or [],
            artifacts=artifacts or [],
        )


@dataclass
class JobEntity:
    """Domain entity for a durable background job."""

    id: str
    type: str
    state: JobState
    priority: int
    created_at: datetime
    project_id: str | None = None
    idempotency_key: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    attempt: int = 0
    max_attempts: int = 1
    timeout_seconds: int = 600
    cancel_requested: bool = False
    created_by: str = "user"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    heartbeat_at: datetime | None = None

    def transition_to(self, target: JobState) -> None:
        assert_job_transition(self.state, target)
        self.state = target
