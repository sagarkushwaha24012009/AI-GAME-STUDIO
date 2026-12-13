"""Built-in Git inspection and commit tools."""

from __future__ import annotations

from typing import Any

from uags.domain.tool import ToolSpec
from uags.errors import AppError, ErrorCode
from uags.services.git.service import GitService
from uags.services.tools.registry import ToolRegistry


def register_git_tools(registry: ToolRegistry, git: GitService) -> None:
    async def git_status(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required")
        return await git.status(str(pid))

    async def git_diff(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required")
        return await git.diff(str(pid), staged=bool(args.get("staged", False)))

    registry.register(
        ToolSpec(
            name="git.status",
            version="1.0.0",
            title="Git Status",
            tier="safe",
            description="Return git working tree status for a project.",
            input_schema={
                "type": "object",
                "properties": {"project_id": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        git_status,
    )
    registry.register(
        ToolSpec(
            name="git.diff",
            version="1.0.0",
            title="Git Diff",
            tier="safe",
            description="Return git working diff for a project.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "staged": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        git_diff,
    )
