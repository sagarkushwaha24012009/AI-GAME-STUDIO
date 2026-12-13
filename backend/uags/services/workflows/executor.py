"""DAG Workflow step executor running inside durable Jobs (Ch. 12.5)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from uags.domain.permission import Actor
from uags.errors import AppError, ErrorCode
from uags.services.jobs.runner import JobContext
from uags.services.tools.executor import ToolExecutor
from uags.services.tools.registry import ToolRegistry
from uags.services.workflows.service import WorkflowService
from uags.services.workflows.validator import parse_workflow_dict, validate_workflow


class WorkflowExecutor:
    """Executes validated DAG workflows step-by-step with checkpoint persistence."""

    def __init__(
        self,
        workflows: WorkflowService,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        agent_runner: Callable[..., Any] | None = None,
    ) -> None:
        self.workflows = workflows
        self.tool_registry = tool_registry
        self.tool_executor = tool_executor
        self.agent_runner = agent_runner

    async def run_job(self, ctx: JobContext) -> dict[str, Any]:
        workflow_id = str(ctx.params.get("workflow_id") or "")
        version = ctx.params.get("version")
        approval_id = ctx.params.get("approval_id")
        if not workflow_id:
            raise AppError(ErrorCode.WF_001, "workflow_id parameter is required")

        draft = self.workflows.get_published_draft(
            workflow_id, int(version) if version is not None else None
        )
        doc = parse_workflow_dict(draft)
        report = validate_workflow(doc, tool_registry=self.tool_registry)
        if not report.valid:
            raise AppError(
                ErrorCode.WF_002,
                f"Workflow {workflow_id!r} failed validation",
                details={"issues": [i.to_dict() for i in report.issues]},
            )

        node_map = {n.id: n for n in doc.nodes}
        outputs: dict[str, Any] = {}

        for seq, node_id in enumerate(report.topo_order, start=1):
            ctx.ensure_not_cancelled()
            node = node_map[node_id]
            ctx.log("info", f"Executing workflow node {node.id} ({node.type})", "stdout")

            if node.type in {"delay", "notify", "join"}:
                node_out: Any = {"status": "ok", "type": node.type}
            elif node.type == "tool_call":
                assert node.tool is not None
                args = dict(node.params)
                if ctx.project_id and "project_id" not in args:
                    args["project_id"] = ctx.project_id
                res = await self.tool_executor.execute(
                    tool_name=node.tool,
                    args=args,
                    actor=Actor(id="user", kind="user"),
                    project_id=ctx.project_id,
                    job_id=ctx.job_id,
                    approval_id=approval_id,
                )
                node_out = res.output
            elif node.type == "agent_task":
                if self.agent_runner is None:
                    raise AppError(ErrorCode.GEN_001, "Agent runtime is not attached to workflow executor")
                node_out = await self.agent_runner(
                    role_id=node.agent or "producer",
                    objective=str(node.params.get("objective") or node.title or "Execute workflow step"),
                    project_id=ctx.project_id,
                    context_extra={"workflow_id": workflow_id, "previous_outputs": outputs},
                )
            elif node.type in {"gate", "approval"}:
                node_out = {"gate": "passed"}
            else:
                node_out = {"skipped_type": node.type}

            outputs[node.id] = node_out
            ctx.checkpoint(seq, node.id, {"node_id": node.id, "output": node_out})

        return {"workflow_id": workflow_id, "steps_executed": len(outputs), "outputs": outputs}
