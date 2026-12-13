"""Impactive atomic filesystem write tools confined inside project roots."""

from __future__ import annotations

from typing import Any

from uags.domain.tool import ToolSpec
from uags.errors import AppError, ErrorCode
from uags.infra.fs import atomic_write_bytes, resolve_inside_root, sha256_bytes
from uags.services.projects.service import ProjectService
from uags.services.tools.registry import ToolRegistry


def register_fs_write_tools(registry: ToolRegistry, projects: ProjectService) -> None:
    def fs_write(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required for fs.write")
        root = projects.get_project_root(str(pid))
        rel = str(args["rel_path"])
        target = resolve_inside_root(root, rel)
        payload = str(args["content"]).encode("utf-8")
        atomic_write_bytes(target, payload)
        return {
            "rel_path": rel,
            "bytes": len(payload),
            "sha256": sha256_bytes(payload),
        }

    def fs_mkdir(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required for fs.mkdir")
        root = projects.get_project_root(str(pid))
        rel = str(args["rel_path"])
        target = resolve_inside_root(root, rel)
        target.mkdir(parents=True, exist_ok=True)
        return {"rel_path": rel, "created": True}

    registry.register(
        ToolSpec(
            name="fs.write",
            version="1.0.0",
            title="Write File Atomically",
            tier="impactive",
            side_effects=True,
            description="Atomically write UTF-8 text content inside a project root.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "rel_path": {"type": "string", "minLength": 1},
                    "content": {"type": "string"},
                },
                "required": ["rel_path", "content"],
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        fs_write,
    )
    registry.register(
        ToolSpec(
            name="fs.mkdir",
            version="1.0.0",
            title="Create Directory",
            tier="impactive",
            side_effects=True,
            description="Create a directory inside a project root.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "rel_path": {"type": "string", "minLength": 1},
                },
                "required": ["rel_path"],
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        fs_mkdir,
    )
