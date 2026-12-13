"""Approval queue and scoped grant lifecycle service (Ch. 18)."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.domain.permission import APPROVAL_TRANSITIONS
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.models import ApprovalRow, GrantRow
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService


class ApprovalService:
    """Manages approval requests, expiration, resolution, and temporary Grants."""

    def __init__(
        self,
        db: Database,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
        default_expiry_minutes: int = 30,
    ) -> None:
        self.db = db
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock
        self.default_expiry_minutes = default_expiry_minutes

    def expire_stale(self) -> int:
        now = self.clock.now()
        expired_ids: list[str] = []
        with self.db.write_session() as session:
            rows = session.exec(
                select(ApprovalRow).where(ApprovalRow.state == "pending")
            ).all()
            for row in rows:
                if row.expires_at is not None:
                    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=now.tzinfo)
                    if exp <= now:
                        row.state = "expired"
                        row.resolved_at = now
                        row.resolved_by = "system"
                        row.reason = "Approval timed out"
                        session.add(row)
                        expired_ids.append(row.id)
            if expired_ids:
                session.commit()
        for aid in expired_ids:
            self.audit.append("system", "approval.expired", subject=aid)
            if self.events:
                self.events.publish("approval.resolved", {"id": aid, "state": "expired"})
        return len(expired_ids)

    def create_approval(
        self,
        *,
        actor: str,
        kind: str,
        tier: str,
        title: str,
        tool_name: str | None = None,
        detail: dict[str, Any] | None = None,
        project_id: str | None = None,
        job_id: str | None = None,
        agent_run_id: str | None = None,
        expiry_minutes: int | None = None,
    ) -> dict[str, Any]:
        now = self.clock.now()
        exp = now + timedelta(minutes=expiry_minutes or self.default_expiry_minutes)
        row = ApprovalRow(
            id=new_uuid(),
            job_id=job_id,
            agent_run_id=agent_run_id,
            project_id=project_id,
            actor=actor,
            tool_name=tool_name,
            kind=kind,
            tier=tier,
            title=title[:200],
            detail_json=json.dumps(detail or {}, ensure_ascii=False, default=str),
            state="pending",
            requested_at=now,
            expires_at=exp,
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(
            actor,
            "approval.requested",
            subject=row.id,
            detail={"kind": kind, "tool": tool_name, "tier": tier, "title": title},
        )
        data = self._serialize_approval(row)
        if self.events:
            self.events.publish("approval.requested", data)
        return data

    def list_approvals(self, state: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        self.expire_stale()
        with self.db.read_session() as session:
            stmt = select(ApprovalRow).order_by(desc(ApprovalRow.requested_at)).limit(limit)
            if state:
                stmt = stmt.where(ApprovalRow.state == state)
            rows = session.exec(stmt).all()
        return [self._serialize_approval(r) for r in rows]

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        self.expire_stale()
        with self.db.read_session() as session:
            row = session.get(ApprovalRow, approval_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Approval {approval_id!r} not found")
            return self._serialize_approval(row)

    def resolve_approval(
        self,
        approval_id: str,
        *,
        decision: str,
        resolved_by: str = "user",
        reason: str | None = None,
        grant_minutes: int | None = 30,
    ) -> dict[str, Any]:
        self.expire_stale()
        if decision not in {"approved", "denied"}:
            raise AppError(ErrorCode.GEN_003, f"Invalid approval decision: {decision!r}")

        now = self.clock.now()
        grant_id: str | None = None
        with self.db.write_session() as session:
            row = session.get(ApprovalRow, approval_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Approval {approval_id!r} not found")
            allowed_targets = APPROVAL_TRANSITIONS.get(row.state, frozenset())
            if decision not in allowed_targets:
                raise AppError(
                    ErrorCode.GEN_002,
                    f"Approval {approval_id} is already in state {row.state!r}",
                )
            row.state = decision
            row.resolved_at = now
            row.resolved_by = resolved_by
            row.reason = reason
            session.add(row)

            if decision == "approved" and row.tool_name and grant_minutes and grant_minutes > 0:
                grant = GrantRow(
                    id=new_uuid(),
                    actor=row.actor,
                    tool=row.tool_name,
                    scope_json=row.detail_json,
                    project_id=row.project_id,
                    created_at=now,
                    expires_at=now + timedelta(minutes=grant_minutes),
                    granted_by=resolved_by,
                    reason=reason or f"Approved via {approval_id}",
                    revoked=False,
                )
                session.add(grant)
                grant_id = grant.id

            session.commit()
            session.refresh(row)

        self.audit.append(
            resolved_by,
            f"approval.{decision}",
            subject=approval_id,
            detail={"reason": reason, "grant_id": grant_id, "tool": row.tool_name},
        )
        data = self._serialize_approval(row)
        data["grant_id"] = grant_id
        if self.events:
            self.events.publish("approval.resolved", data)
        return data

    def list_grants(self, active_only: bool = True) -> list[dict[str, Any]]:
        now = self.clock.now()
        with self.db.read_session() as session:
            rows = session.exec(select(GrantRow).order_by(desc(GrantRow.created_at))).all()
        out: list[dict[str, Any]] = []
        for r in rows:
            exp = r.expires_at if r.expires_at.tzinfo else r.expires_at.replace(tzinfo=now.tzinfo)
            is_active = (not r.revoked) and (exp > now)
            if active_only and not is_active:
                continue
            out.append(self._serialize_grant(r, is_active))
        return out

    def create_grant(
        self,
        *,
        actor: str,
        tool: str,
        duration_minutes: int = 30,
        project_id: str | None = None,
        scope: dict[str, Any] | None = None,
        granted_by: str = "user",
        reason: str | None = None,
    ) -> dict[str, Any]:
        now = self.clock.now()
        row = GrantRow(
            id=new_uuid(),
            actor=actor,
            tool=tool,
            scope_json=json.dumps(scope or {}, ensure_ascii=False, default=str),
            project_id=project_id,
            created_at=now,
            expires_at=now + timedelta(minutes=max(1, duration_minutes)),
            granted_by=granted_by,
            reason=reason,
            revoked=False,
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        self.audit.append(
            granted_by,
            "grant.created",
            subject=row.id,
            detail={"actor": actor, "tool": tool, "project_id": project_id, "minutes": duration_minutes},
        )
        return self._serialize_grant(row, True)

    def revoke_grant(self, grant_id: str, actor: str = "user", reason: str | None = None) -> dict[str, Any]:
        with self.db.write_session() as session:
            row = session.get(GrantRow, grant_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Grant {grant_id!r} not found")
            row.revoked = True
            session.add(row)
            session.commit()
            session.refresh(row)
        self.audit.append(actor, "grant.revoked", subject=grant_id, detail={"reason": reason})
        return self._serialize_grant(row, False)

    @staticmethod
    def _serialize_approval(row: ApprovalRow) -> dict[str, Any]:
        try:
            detail = json.loads(row.detail_json or "{}")
        except json.JSONDecodeError:
            detail = {}
        return {
            "id": row.id,
            "job_id": row.job_id,
            "agent_run_id": row.agent_run_id,
            "project_id": row.project_id,
            "actor": row.actor,
            "tool_name": row.tool_name,
            "kind": row.kind,
            "tier": row.tier,
            "title": row.title,
            "detail": detail,
            "state": row.state,
            "requested_at": row.requested_at.isoformat(),
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
            "resolved_by": row.resolved_by,
            "reason": row.reason,
        }

    @staticmethod
    def _serialize_grant(row: GrantRow, active: bool) -> dict[str, Any]:
        try:
            scope = json.loads(row.scope_json or "{}")
        except json.JSONDecodeError:
            scope = {}
        return {
            "id": row.id,
            "actor": row.actor,
            "tool": row.tool,
            "scope": scope,
            "project_id": row.project_id,
            "created_at": row.created_at.isoformat(),
            "expires_at": row.expires_at.isoformat(),
            "granted_by": row.granted_by,
            "reason": row.reason,
            "revoked": row.revoked,
            "active": active,
        }
