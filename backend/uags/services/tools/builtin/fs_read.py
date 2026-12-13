"""Safe read/list/search filesystem tools confined via `resolve_inside_root`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from uags.domain.tool import ToolSpec
from uags.errors import AppError, ErrorCode
from uags.infra.fs import resolve_inside_root
from uags.services.projects.service import ProjectService
from uags.services.tools.registry import ToolRegistry


def register_fs_read_tools(registry: ToolRegistry, projects: ProjectService) -> None:
    def _root(ctx: dict[str, Any], args: dict[str, Any]) -> Path:
        pid = args.get("project_id") or ctx.get("project_id")
        if not pid:
            raise AppError(ErrorCode.GEN_003, "project_id is required for filesystem tools")
        return projects.get_project_root(str(pid))

    def fs_list(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        root = _root(ctx, args)
        rel = str(args.get("rel_path", "."))
        target = root if rel in {".", ""} else resolve_inside_root(root, rel)
        if not target.is_dir():
            raise AppError(ErrorCode.FS_002, f"Directory not found: {rel}")
        limit = min(int(args.get("limit", 200)), 500)
        items = []
        for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:limit]:
            items.append(
                {
                    "name": entry.name,
                    "is_dir": entry.is_dir(),
                    "bytes": entry.stat().st_size if entry.is_file() else 0,
                }
            )
        return {"rel_path": rel, "entries": items}

    def fs_read(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        root = _root(ctx, args)
        rel = str(args["rel_path"])
        target = resolve_inside_root(root, rel)
        if not target.is_file():
            raise AppError(ErrorCode.FS_002, f"File not found: {rel}")
        max_bytes = min(int(args.get("max_bytes", 32768)), 65536)
        raw = target.read_bytes()
        if b"\x00" in raw[:1024]:
            raise AppError(ErrorCode.FS_003, f"Binary file cannot be read as UTF-8 text: {rel}")
        text = raw[:max_bytes].decode("utf-8", errors="replace")
        return {
            "rel_path": rel,
            "bytes": len(raw),
            "truncated": len(raw) > max_bytes,
            "content": text,
        }

    def fs_search(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        root = _root(ctx, args)
        pattern = str(args["query"]).lower()
        rel = str(args.get("rel_path", "."))
        base = root if rel in {".", ""} else resolve_inside_root(root, rel)
        if not base.is_dir():
            raise AppError(ErrorCode.FS_002, f"Directory not found: {rel}")
        matches: list[dict[str, Any]] = []
        for f in sorted(base.rglob("*")):
            if len(matches) >= 100 or not f.is_file():
                continue
            if any(part in {".git", "Library", "Temp", "node_modules"} for part in f.parts):
                continue
            if f.stat().st_size > 512_000:
                continue
            try:
                content = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for idx, line in enumerate(content.splitlines(), start=1):
                if pattern in line.lower():
                    matches.append(
                        {
                            "file": str(f.relative_to(root)).replace("\\", "/"),
                            "line": idx,
                            "snippet": line[:200],
                        }
                    )
                    if len(matches) >= 100:
                        break
        return {"query": args["query"], "matches": matches}

    registry.register(
        ToolSpec(
            name="fs.list",
            version="1.0.0",
            title="List Directory",
            tier="safe",
            description="List files and subdirectories inside a project directory.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "rel_path": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 500},
                },
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        fs_list,
    )
    registry.register(
        ToolSpec(
            name="fs.read",
            version="1.0.0",
            title="Read Text File",
            tier="safe",
            description="Read a UTF-8 text file inside the project workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "rel_path": {"type": "string", "minLength": 1},
                    "max_bytes": {"type": "integer", "minimum": 1, "maximum": 65536},
                },
                "required": ["rel_path"],
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        fs_read,
    )
    registry.register(
        ToolSpec(
            name="fs.search",
            version="1.0.0",
            title="Search Project Files",
            tier="safe",
            description="Search UTF-8 project text files for a substring.",
            input_schema={
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "query": {"type": "string", "minLength": 1},
                    "rel_path": {"type": "string"},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            output_schema={"type": "object"},
        ),
        fs_search,
    )
