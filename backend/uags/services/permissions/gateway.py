"""Permission Gateway enforcing static tiers, active Grants, and Approval gates (Ch. 18)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from sqlmodel import select

from uags.clock import Clock, default_clock
from uags.domain.permission import Actor, Decision
from uags.domain.tool import PermissionTier
from uags.errors import ErrorCode
from uags.infra.db import Database
from uags.infra.models import ApprovalRow, GrantRow
from uags.services.permissions.approvals import ApprovalService
from uags.services.permissions.audit import AuditService


class PermissionGateway:
    """Central authorization gate for all tools and impactive actions."""

    def __init__(
        self,
        db: Database,
        audit: AuditService,
        approvals: ApprovalService,
        preset_path: Path | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.audit = audit
        self.approvals = approvals
        self.clock = clock or default_clock
        self.preset_rules = self._load_preset(preset_path)

    @staticmethod
    def _load_preset(preset_path: Path | None) -> dict[str, Any]:
        if preset_path and preset_path.is_file():
            data = yaml.safe_load(preset_path.read_text(encoding="utf-8")) or {}
            if isinstance(data, dict):
                return data
        return {}

    def _find_matching_grant(
        self,
        actor_label: str,
        tool_name: str,
        project_id: str | None,
        args: dict[str, Any],
    ) -> GrantRow | None:
        now = self.clock.now()
        with self.db.read_session() as session:
            rows = session.exec(
                select(GrantRow).where(
                    GrantRow.actor == actor_label,
                    GrantRow.tool == tool_name,
                    GrantRow.revoked == False,  # noqa: E712
                )
            ).all()
        for g in rows:
            exp = g.expires_at if g.expires_at.tzinfo else g.expires_at.replace(tzinfo=now.tzinfo)
            if exp <= now:
                continue
            if g.project_id is not None and g.project_id != project_id:
                continue
            try:
                scope = json.loads(g.scope_json or "{}")
            except json.JSONDecodeError:
                scope = {}
            prefix = scope.get("path_prefix")
            if prefix:
                rel_path = str(args.get("rel_path") or args.get("path") or "")
                if not rel_path.startswith(str(prefix)):
                    continue
            return g
        return None

    def _find_approved_request(self, approval_id: str | None, tool_name: str) -> ApprovalRow | None:
        if not approval_id:
            return None
        with self.db.read_session() as session:
            row = session.get(ApprovalRow, approval_id)
            if row is not None and row.state == "approved" and row.tool_name in (None, tool_name):
                return row
        return None

    def authorize(
        self,
        *,
        actor: Actor | str,
        tool_name: str,
        tier: PermissionTier,
        args: dict[str, Any] | None = None,
        project_id: str | None = None,
        job_id: str | None = None,
        agent_run_id: str | None = None,
        approval_id: str | None = None,
        create_approval: bool = True,
    ) -> Decision:
        actor_label = actor.label if isinstance(actor, Actor) else str(actor)
        is_agent = actor.kind == "agent" if isinstance(actor, Actor) else actor_label.startswith("agent:")
        clean_args = args or {}

        # Rule 5: `restricted` is NEVER granted to agents
        if tier == "restricted":
            if is_agent:
                self.audit.append(
                    actor_label,
                    "permission.denied_restricted",
                    subject=tool_name,
                    detail={"tier": tier},
                )
                return Decision.deny(
                    ErrorCode.PERM_001.value,
                    "Restricted actions are never granted to autonomous agents",
                )
            approved = self._find_approved_request(approval_id, tool_name)
            if approved is not None:
                return Decision.allow("explicit_restricted_approval")
            if create_approval:
                req = self.approvals.create_approval(
                    actor=actor_label,
                    kind="restricted_action",
                    tier=tier,
                    title=f"Restricted action requested: {tool_name}",
                    tool_name=tool_name,
                    detail={"tool": tool_name, "args": clean_args, "project_id": project_id},
                    project_id=project_id,
                    job_id=job_id,
                    agent_run_id=agent_run_id,
                )
                return Decision.require_approval(
                    "Restricted action requires explicit human approval",
                    scope={"approval_id": req["id"]},
                )
            return Decision.require_approval("Restricted action requires explicit human approval")

        if tier == "safe":
            return Decision.allow("safe_tier")

        # tier == "impactive"
        approved = self._find_approved_request(approval_id, tool_name)
        if approved is not None:
            return Decision.allow("approved_request")

        grant = self._find_matching_grant(actor_label, tool_name, project_id, clean_args)
        if grant is not None:
            return Decision.allow("active_grant", grant_id=grant.id)

        if not create_approval:
            return Decision.require_approval(f"Approval required for impactive tool {tool_name}")

        req = self.approvals.create_approval(
            actor=actor_label,
            kind="tool_execution",
            tier=tier,
            title=f"Allow {actor_label} to run {tool_name}",
            tool_name=tool_name,
            detail={"tool": tool_name, "args": clean_args, "project_id": project_id},
            project_id=project_id,
            job_id=job_id,
            agent_run_id=agent_run_id,
        )
        return Decision.require_approval(
            f"Approval required for impactive tool {tool_name}",
            scope={"approval_id": req["id"]},
        )
