"""Permission model domain contracts: Policy, Decision, Grant, Approval state machine.

Layer: L4 pure domain (Ch. 18, Ch. 39.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from uags.domain.errors import IllegalTransition

DecisionKind = Literal["allow", "deny", "require_approval"]
ApprovalState = Literal["pending", "approved", "denied", "expired"]
UserProfile = Literal["owner", "operator", "viewer"]

APPROVAL_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"approved", "denied", "expired"},
    "approved": set(),
    "denied": set(),
    "expired": set(),
}


def assert_approval_transition(from_state: str, to_state: str) -> None:
    allowed = APPROVAL_TRANSITIONS.get(from_state)
    if allowed is None or to_state not in allowed:
        raise IllegalTransition("Approval", from_state, to_state)


@dataclass(frozen=True)
class Actor:
    """Identity requesting a tool or operation."""

    kind: Literal["user", "agent", "system"]
    id: str
    profile: UserProfile = "owner"

    @property
    def label(self) -> str:
        if self.kind == "agent":
            return f"agent:{self.id}"
        return self.id


@dataclass(frozen=True)
class Decision:
    """Deterministic result from PermissionGateway.authorize()."""

    kind: DecisionKind
    reason: str
    error_code: str | None = None
    grant_id: str | None = None
    scope: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def allow(cls, reason: str, grant_id: str | None = None) -> Decision:
        return cls(kind="allow", reason=reason, grant_id=grant_id)

    @classmethod
    def deny(cls, error_code: str, reason: str) -> Decision:
        return cls(kind="deny", error_code=error_code, reason=reason)

    @classmethod
    def require_approval(cls, reason: str, scope: dict[str, Any] | None = None) -> Decision:
        return cls(kind="require_approval", reason=reason, scope=scope or {})


@dataclass(frozen=True)
class GrantEntity:
    """Scoped, time-bounded permission grant issued by a human."""

    id: str
    actor: str
    tool: str
    scope: dict[str, Any]
    project_id: str | None
    created_at: datetime
    expires_at: datetime
    granted_by: str
    reason: str | None = None
    revoked: bool = False

    def matches(
        self,
        actor_label: str,
        tool_name: str,
        project_id: str | None,
        path_prefix: str | None,
        now: datetime,
    ) -> bool:
        if self.revoked or self.expires_at <= now:
            return False
        if self.actor != actor_label and self.actor != "*":
            return False
        if self.tool != tool_name and not (
            self.tool.endswith(".*") and tool_name.startswith(self.tool[:-1])
        ):
            return False
        if self.project_id is not None and self.project_id != project_id:
            return False
        grant_prefix = self.scope.get("path_prefix")
        if grant_prefix:
            if not path_prefix:
                return False
            if not path_prefix.replace("\\", "/").startswith(str(grant_prefix).replace("\\", "/")):
                return False
        return True
