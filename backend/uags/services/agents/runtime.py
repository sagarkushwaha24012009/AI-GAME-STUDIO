"""Bounded AgentRuntime with least-privilege tool gating and claim verification (Ch. 14)."""

from __future__ import annotations

import json
import time
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.domain.agent import Budget, Claim
from uags.domain.permission import Actor
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.fs import resolve_inside_root
from uags.infra.models import AgentMessageRow, AgentRunRow, ToolCallRow
from uags.providers.base import ProviderMessage
from uags.providers.registry import ProviderRegistry
from uags.services.agents.context import ContextBuilder
from uags.services.agents.roles import RoleRegistry
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService
from uags.services.projects.service import ProjectService
from uags.services.tools.executor import ToolExecutor
from uags.services.tools.registry import ToolRegistry


class AgentRuntime:
    """Executes bounded specialist agent runs with verifiable claim checking."""

    def __init__(
        self,
        *,
        db: Database,
        roles: RoleRegistry,
        providers: ProviderRegistry,
        context_builder: ContextBuilder,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        projects: ProjectService,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.roles = roles
        self.providers = providers
        self.context_builder = context_builder
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor
        self.projects = projects
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock

    async def run(
        self,
        *,
        role_id: str,
        objective: str,
        project_id: str | None = None,
        provider_id: str | None = None,
        model: str | None = None,
        budget: Budget | None = None,
        context_extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        role = self.roles.get(role_id)
        lim = budget or role.default_budget
        provider = self.providers.resolve_provider(provider_id)
        snapshot, ctx_sha = self.context_builder.build_snapshot(
            project_id=project_id,
            objective=objective,
            extra=context_extra,
        )

        run_id = new_uuid()
        now = self.clock.now()
        run_row = AgentRunRow(
            id=run_id,
            project_id=project_id,
            role_id=role.id,
            status="running",
            objective=objective[:4000],
            provider_id=provider.id,
            model_id=model,
            routing_json=json.dumps({"provider_id": provider.id, "role": role.id}),
            context_snapshot_json=json.dumps(snapshot, ensure_ascii=False, default=str),
            context_sha256=ctx_sha,
            created_at=now,
        )
        with self.db.write_session() as session:
            session.add(run_row)
            session.commit()

        allowed_set = set(role.grants)
        allowed_tool_specs = [
            {
                "type": "function",
                "function": {
                    "name": s["name"],
                    "description": s["description"],
                    "parameters": s["input_schema"],
                },
            }
            for s in self.tool_registry.list_specs()
            if s["name"] in allowed_set
        ]

        messages = [
            ProviderMessage(role="system", content=role.prompt_text),
            ProviderMessage(
                role="user",
                content=(
                    f"Objective:\n{objective}\n\n"
                    f"Verified Context Snapshot (sha256={ctx_sha}):\n"
                    f"{json.dumps(snapshot, indent=2, ensure_ascii=False)}"
                ),
            ),
        ]
        msg_seq = 0
        for m in messages:
            msg_seq += 1
            self._save_msg(run_id, msg_seq, m.role, m.content)

        tokens_in = 0
        tokens_out = 0
        tool_calls_count = 0
        final_text = ""
        status = "succeeded"
        actor = Actor(id=f"agent:{role.id}", kind="agent")

        wall_limit_s = lim.wall_clock_minutes * 60.0
        max_turns = 6
        for _turn in range(max_turns):
            if (time.monotonic() - t0) > wall_limit_s:
                status = "timed_out"
                break
            resp = await provider.generate(
                messages,
                model=model,
                tools=allowed_tool_specs if provider.capabilities.supports_tools else None,
            )
            tokens_in += resp.tokens_in
            tokens_out += resp.tokens_out
            self.providers.record_usage(provider.id, resp.tokens_in, resp.tokens_out)

            if resp.content:
                msg_seq += 1
                self._save_msg(run_id, msg_seq, "assistant", resp.content)
                messages.append(ProviderMessage(role="assistant", content=resp.content))
                final_text = resp.content

            if not resp.tool_calls:
                break

            for tc in resp.tool_calls:
                tool_calls_count += 1
                if tool_calls_count > lim.max_tool_calls:
                    status = "budget_exceeded"
                    break
                if tc.name not in allowed_set:
                    tool_out = {
                        "error": f"Tool {tc.name!r} is outside least-privilege allowlist for role {role.id!r}"
                    }
                else:
                    args = dict(tc.arguments)
                    if project_id and "project_id" not in args and tc.name.startswith(("fs.", "project.", "git.")):
                        args["project_id"] = project_id
                    try:
                        res = await self.tool_executor.execute(
                            tool_name=tc.name,
                            args=args,
                            actor=actor,
                            project_id=project_id,
                            agent_run_id=run_id,
                        )
                        tool_out = {"ok": True, "output": res.output}
                    except AppError as exc:
                        tool_out = {
                            "ok": False,
                            "error_code": exc.code.value,
                            "message": exc.message,
                            "details": exc.details,
                        }

                msg_seq += 1
                t_content = json.dumps(tool_out, ensure_ascii=False, default=str)
                self._save_msg(run_id, msg_seq, "tool", t_content)
                messages.append(ProviderMessage(role="tool", content=t_content, name=tc.name))

            if status != "succeeded":
                break

        # Verify structured claims if returned as JSON
        claims, unverified = self._verify_claims(final_text, project_id, run_id)
        wall_s = round(time.monotonic() - t0, 3)
        result_payload = {
            "summary": final_text,
            "claims": [{"kind": c.kind, "target": c.target, "statement": c.statement, "verified": c.verified} for c in claims],
            "unverified_claims": unverified,
            "tool_calls": tool_calls_count,
        }

        with self.db.write_session() as session:
            row = session.get(AgentRunRow, run_id)
            if row is not None:
                row.status = status
                row.result_json = json.dumps(result_payload, ensure_ascii=False, default=str)
                row.tokens_in = tokens_in
                row.tokens_out = tokens_out
                row.wall_clock_s = wall_s
                row.finished_at = self.clock.now()
                session.add(row)
                session.commit()
                session.refresh(row)
                serialized = self._serialize_run(row)
            else:
                serialized = {"id": run_id, "status": status}

        self.audit.append(
            f"agent:{role.id}",
            "agent.run_finished",
            subject=run_id,
            detail={"status": status, "tokens_in": tokens_in, "tokens_out": tokens_out, "unverified_claims": len(unverified)},
        )
        if self.events:
            self.events.publish("agent.run_finished", serialized)
        return serialized

    def _verify_claims(
        self,
        raw_text: str,
        project_id: str | None,
        run_id: str,
    ) -> tuple[list[Claim], list[dict[str, Any]]]:
        claims: list[Claim] = []
        unverified: list[dict[str, Any]] = []
        try:
            parsed = json.loads(raw_text)
        except Exception:
            return claims, unverified
        if not isinstance(parsed, dict) or not isinstance(parsed.get("claims"), list):
            return claims, unverified

        with self.db.read_session() as session:
            executed_tools = {
                r.tool_name
                for r in session.exec(select(ToolCallRow).where(ToolCallRow.agent_run_id == run_id)).all()
                if r.outcome == "ok"
            }

        for item in parsed["claims"]:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "unknown")
            target = str(item.get("target") or "")
            detail = str(item.get("detail") or "")
            verified = False
            if kind == "file_exists" and project_id and target:
                try:
                    root = self.projects.get_project_root(project_id)
                    p = resolve_inside_root(root, target)
                    verified = p.exists()
                except Exception:
                    verified = False
            elif kind == "tool_executed" and target:
                verified = target in executed_tools

            c = Claim(kind=kind, target=target, statement=detail, verified=verified)
            claims.append(c)
            if not verified:
                unverified.append({"kind": kind, "target": target, "detail": detail})
        return claims, unverified

    def _save_msg(self, run_id: str, seq: int, role: str, content: str) -> None:
        with self.db.write_session() as session:
            session.add(
                AgentMessageRow(
                    id=new_uuid(),
                    run_id=run_id,
                    seq=seq,
                    role=role,
                    content=content[:32768],
                    created_at=self.clock.now(),
                )
            )
            session.commit()

    def list_runs(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            stmt = select(AgentRunRow).order_by(desc(AgentRunRow.created_at)).limit(limit)
            if project_id:
                stmt = stmt.where(AgentRunRow.project_id == project_id)
            rows = session.exec(stmt).all()
        return [self._serialize_run(r) for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            row = session.get(AgentRunRow, run_id)
            if row is None:
                raise AppError(ErrorCode.GEN_004, f"Agent run {run_id!r} not found")
            msgs = session.exec(
                select(AgentMessageRow).where(AgentMessageRow.run_id == run_id).order_by(AgentMessageRow.seq)
            ).all()
        out = self._serialize_run(row)
        out["messages"] = [
            {"seq": m.seq, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
            for m in msgs
        ]
        return out

    @staticmethod
    def _serialize_run(row: AgentRunRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "project_id": row.project_id,
            "role_id": row.role_id,
            "status": row.status,
            "objective": row.objective,
            "provider_id": row.provider_id,
            "model_id": row.model_id,
            "context_sha256": row.context_sha256,
            "result": json.loads(row.result_json) if row.result_json else None,
            "tokens_in": row.tokens_in,
            "tokens_out": row.tokens_out,
            "wall_clock_s": row.wall_clock_s,
            "created_at": row.created_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        }
