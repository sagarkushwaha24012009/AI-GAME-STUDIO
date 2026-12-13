"""Validated, permission-gated, timeout-bounded tool executor (Ch. 19)."""

from __future__ import annotations

import asyncio
import inspect
import json
import time
from typing import Any

import jsonschema

from uags.clock import Clock, default_clock
from uags.domain.permission import Actor
from uags.domain.tool import ToolResult
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.fs import sha256_bytes
from uags.infra.models import ToolCallRow
from uags.logging import redact_value
from uags.services.permissions.audit import AuditService
from uags.services.permissions.gateway import PermissionGateway
from uags.services.tools.registry import ToolRegistry


def _cap_output(data: Any, max_bytes: int) -> tuple[Any, bool]:
    encoded = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
    if len(encoded) <= max_bytes:
        return data, False
    preview = encoded[: max(256, max_bytes - 128)].decode("utf-8", errors="ignore")
    return {"truncated": True, "original_bytes": len(encoded), "preview": preview}, True


class ToolExecutor:
    """Executes registered tools with JSON-Schema checks, permission gates, and audit logging."""

    def __init__(
        self,
        registry: ToolRegistry,
        permissions: PermissionGateway,
        audit: AuditService,
        db: Database,
        clock: Clock | None = None,
    ) -> None:
        self.registry = registry
        self.permissions = permissions
        self.audit = audit
        self.db = db
        self.clock = clock or default_clock

    async def execute(
        self,
        *,
        tool_name: str,
        args: dict[str, Any] | None = None,
        actor: Actor | str = "user",
        project_id: str | None = None,
        job_id: str | None = None,
        agent_run_id: str | None = None,
        approval_id: str | None = None,
    ) -> ToolResult:
        t0 = time.monotonic()
        tool = self.registry.get(tool_name)
        clean_args = args or {}
        args_bytes = json.dumps(clean_args, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
        args_hash = sha256_bytes(args_bytes)
        actor_obj = (
            actor
            if isinstance(actor, Actor)
            else Actor(kind="agent" if str(actor).startswith("agent:") else "user", id=str(actor))
        )

        # 1. JSON-Schema validation
        try:
            jsonschema.validate(instance=clean_args, schema=tool.spec.input_schema)
        except jsonschema.ValidationError as exc:
            self._record_call(
                actor_obj.label, tool_name, tool.spec.tier, args_hash,
                outcome="validation_error", error_code=ErrorCode.TOOL_002.value,
                duration_ms=(time.monotonic() - t0) * 1000.0,
                job_id=job_id, agent_run_id=agent_run_id,
            )
            raise AppError(
                ErrorCode.TOOL_002,
                f"Invalid arguments for tool {tool_name!r}: {exc.message}",
                details={"path": list(exc.path)},
            ) from exc

        # 2. Permission authorization
        decision = self.permissions.authorize(
            actor=actor_obj,
            tool_name=tool_name,
            tier=tool.spec.tier,
            args=clean_args,
            project_id=project_id,
            job_id=job_id,
            agent_run_id=agent_run_id,
            approval_id=approval_id,
        )
        if decision.kind != "allow":
            requires_approval = decision.kind == "require_approval"
            err_code = ErrorCode.PERM_002 if requires_approval else ErrorCode.PERM_001
            self._record_call(
                actor_obj.label, tool_name, tool.spec.tier, args_hash,
                outcome="denied", error_code=err_code.value,
                duration_ms=(time.monotonic() - t0) * 1000.0,
                job_id=job_id, agent_run_id=agent_run_id,
            )
            raise AppError(
                err_code,
                decision.reason,
                details={
                    "tool": tool_name,
                    "tier": tool.spec.tier,
                    "requires_approval": requires_approval,
                    "approval_id": decision.scope.get("approval_id"),
                },
            )

        # 3. Execute with timeout
        ctx = {
            "actor": actor_obj.label,
            "project_id": project_id,
            "job_id": job_id,
            "agent_run_id": agent_run_id,
        }
        try:
            maybe = tool.handler(clean_args, ctx)
            if inspect.isawaitable(maybe):
                raw_out = await asyncio.wait_for(maybe, timeout=tool.spec.timeout_s)
            else:
                raw_out = maybe
        except TimeoutError as exc:
            dur = (time.monotonic() - t0) * 1000.0
            self._record_call(
                actor_obj.label, tool_name, tool.spec.tier, args_hash,
                outcome="timeout", error_code=ErrorCode.TOOL_003.value,
                duration_ms=dur, job_id=job_id, agent_run_id=agent_run_id,
            )
            raise AppError(
                ErrorCode.TOOL_003,
                f"Tool {tool_name!r} timed out after {tool.spec.timeout_s}s",
            ) from exc
        except AppError as exc:
            dur = (time.monotonic() - t0) * 1000.0
            self._record_call(
                actor_obj.label, tool_name, tool.spec.tier, args_hash,
                outcome="error", error_code=exc.code.value,
                duration_ms=dur, job_id=job_id, agent_run_id=agent_run_id,
            )
            raise
        except Exception as exc:
            dur = (time.monotonic() - t0) * 1000.0
            self._record_call(
                actor_obj.label, tool_name, tool.spec.tier, args_hash,
                outcome="error", error_code=ErrorCode.TOOL_004.value,
                duration_ms=dur, job_id=job_id, agent_run_id=agent_run_id,
            )
            raise AppError(
                ErrorCode.TOOL_004,
                f"Tool {tool_name!r} failed: {exc}",
            ) from exc

        dur = (time.monotonic() - t0) * 1000.0
        redacted_out = redact_value(raw_out)
        capped_out, truncated = _cap_output(redacted_out, tool.spec.max_output_bytes)
        if not isinstance(capped_out, dict):
            capped_out = {"value": capped_out}
        self._record_call(
            actor_obj.label, tool_name, tool.spec.tier, args_hash,
            outcome="ok", error_code=None,
            duration_ms=dur, job_id=job_id, agent_run_id=agent_run_id,
        )
        if tool.spec.tier in ("impactive", "restricted"):
            self.audit.append(
                actor_obj.label,
                "tool.executed",
                subject=tool_name,
                detail={"project_id": project_id, "args_sha256": args_hash, "duration_ms": round(dur, 2)},
            )
        return ToolResult.success(
            output=capped_out,
            duration_ms=dur,
            truncated=truncated,
        )

    def _record_call(
        self,
        actor: str,
        tool_name: str,
        tier: str,
        args_hash: str,
        *,
        outcome: str,
        error_code: str | None,
        duration_ms: float,
        job_id: str | None,
        agent_run_id: str | None,
    ) -> None:
        row = ToolCallRow(
            id=new_uuid(),
            job_id=job_id,
            agent_run_id=agent_run_id,
            actor=actor,
            tool_name=tool_name,
            tier=tier,
            args_sha256=args_hash,
            outcome=outcome,
            error_code=error_code,
            duration_ms=round(duration_ms, 2),
            created_at=self.clock.now(),
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
