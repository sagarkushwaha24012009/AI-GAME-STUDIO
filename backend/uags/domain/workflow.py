"""Workflow domain entities, node types, and state machines.

Layer: L4 pure domain (Ch. 12.2, Ch. 12.6, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from uags.domain.errors import IllegalTransition

WorkflowNodeType = Literal[
    "agent_task",
    "tool_call",
    "gate",
    "approval",
    "subworkflow",
    "join",
    "map",
    "delay",
    "notify",
]

WorkflowRunState = Literal[
    "created",
    "validating",
    "invalid",
    "ready",
    "running",
    "awaiting_approval",
    "cancelling",
    "cancelled",
    "failing",
    "failed",
    "blocked_by_human",
    "interrupted",
    "succeeded",
]

NodeInstanceState = Literal[
    "pending",
    "running",
    "awaiting_approval",
    "succeeded",
    "failed",
    "skipped",
    "cancelled",
    "denied",
]

WORKFLOW_RUN_TRANSITIONS: dict[str, set[str]] = {
    "created": {"validating", "interrupted"},
    "validating": {"invalid", "ready", "interrupted"},
    "invalid": set(),
    "ready": {"running", "cancelled", "interrupted"},
    "running": {
        "succeeded",
        "awaiting_approval",
        "cancelling",
        "failing",
        "blocked_by_human",
        "interrupted",
    },
    "awaiting_approval": {"running", "cancelling", "blocked_by_human", "interrupted"},
    "cancelling": {"cancelled", "interrupted"},
    "failing": {"failed", "interrupted"},
    "interrupted": {"running", "failed"},
    "succeeded": set(),
    "cancelled": set(),
    "failed": set(),
    "blocked_by_human": set(),
}

NODE_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"running", "awaiting_approval", "skipped", "cancelled"},
    "running": {"succeeded", "failed", "skipped", "cancelled"},
    "awaiting_approval": {"running", "denied", "cancelled"},
    "succeeded": set(),
    "failed": set(),
    "skipped": set(),
    "cancelled": set(),
    "denied": set(),
}


def assert_workflow_run_transition(from_state: str, to_state: str) -> None:
    allowed = WORKFLOW_RUN_TRANSITIONS.get(from_state)
    if allowed is None or to_state not in allowed:
        raise IllegalTransition("WorkflowRun", from_state, to_state)


def assert_node_transition(from_state: str, to_state: str) -> None:
    allowed = NODE_TRANSITIONS.get(from_state)
    if allowed is None or to_state not in allowed:
        raise IllegalTransition("WorkflowNode", from_state, to_state)


@dataclass(frozen=True)
class WorkflowNode:
    id: str
    type: WorkflowNodeType
    agent: str | None = None
    tool: str | None = None
    prompt_file: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    tools: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    on_error: Literal["fail", "continue", "retry"] = "fail"
    title: str | None = None
    subworkflow_id: str | None = None
    items: list[Any] | None = None
    max_items: int | None = None
    condition: str | None = None


@dataclass(frozen=True)
class WorkflowEdge:
    source: str
    target: str
    when: str | None = None


@dataclass(frozen=True)
class WorkflowLimits:
    wall_clock_seconds: int
    model_tokens: int
    max_parallel: int = 1


@dataclass(frozen=True)
class WorkflowDocument:
    schema_version: int
    id: str
    name: str
    nodes: tuple[WorkflowNode, ...]
    limits: WorkflowLimits
    description: str = ""
    project_kind: str = ""
    inputs: tuple[dict[str, Any], ...] = ()
    outputs: tuple[dict[str, Any], ...] = ()
    edges: tuple[WorkflowEdge, ...] = ()
