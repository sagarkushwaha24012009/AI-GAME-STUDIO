"""Built-in safe project inspection tools."""

from __future__ import annotations

from typing import Any

from uags.domain.tool import ToolSpec
from uags.errors import AppError, ErrorCode
from uags.services.projects.service import ProjectService
from uags.services.tools.registry import ToolRegistry


def register_project_tools(registry: ToolRegistry, projects: ProjectService) -> None:
    def project_info(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required")
        return projects.get_project(str(pid))

    def project_tree(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required")
        root = projects.get_project_root(str(pid))
        max_depth = min(int(args.get("max_depth", 3)), 6)
        files: list[str] = []
        for p in sorted(root.rglob("*")):
            if len(files) >= 300:
                break
            rel = p.relative_to(root)
            if len(rel.parts) > max_depth:
                continue
            if any(skip in rel.parts for skip in (".git", "Library", "Temp", "node_modules")):
                continue
            files.append(str(rel).replace("\\", "/") + ("/" if p.is_dir() else ""))
        return {"project_id": pid, "paths": files, "truncated": len(files) >= 300}

    registry.register(
        ToolSpec(
            name="project.info",
            version="1.0.0",
            title="Project Metadata",
            tier="safe",
            description="Return metadata for a registered project.",
            input_schema={
                "type": "object",
                "properties": {"project_id": {"type": "string"}},
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        project_info,
    )
    registry.register(
        ToolSpec(
            name="project.tree",
            version="1.0.0",
            title="Project File Tree",
            tier="safe",
            description="List bounded relative file tree for a project.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "max_depth": {"type": "integer", "minimum": 1, "maximum": 6},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        project_tree,
    )
