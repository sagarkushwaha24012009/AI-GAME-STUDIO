"""In-memory and persisted ToolRegistry (Ch. 19)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from uags.domain.tool import ToolSpec
from uags.errors import AppError, ErrorCode
from uags.infra.db import Database
from uags.infra.models import ToolSpecRow

ToolHandler = Callable[[dict[str, Any], dict[str, Any]], Awaitable[Any] | Any]


@dataclass(slots=True)
class RegisteredTool:
    spec: ToolSpec
    handler: ToolHandler


class ToolRegistry:
    """Registry holding tool specs and callables."""

    def __init__(self, db: Database | None = None) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self.db = db

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        self._tools[spec.name] = RegisteredTool(spec=spec, handler=handler)

    def get(self, name: str) -> RegisteredTool:
        tool = self._tools.get(name)
        if tool is None:
            raise AppError(ErrorCode.TOOL_001, f"Unknown tool {name!r}")
        return tool

    def has(self, name: str) -> bool:
        return name in self._tools

    def list_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.spec.name,
                "version": t.spec.version,
                "title": t.spec.title,
                "tier": t.spec.tier,
                "description": t.spec.description,
                "input_schema": t.spec.input_schema,
                "timeout_s": t.spec.timeout_s,
                "max_output_bytes": t.spec.max_output_bytes,
                "review_state": t.spec.review_state,
            }
            for t in sorted(self._tools.values(), key=lambda x: x.spec.name)
        ]

    def sync_to_db(self) -> int:
        if self.db is None:
            return 0
        with self.db.write_session() as session:
            for t in self._tools.values():
                spec_json = json.dumps(
                    {
                        "name": t.spec.name,
                        "version": t.spec.version,
                        "title": t.spec.title,
                        "tier": t.spec.tier,
                        "description": t.spec.description,
                        "input_schema": t.spec.input_schema,
                        "timeout_s": t.spec.timeout_s,
                        "max_output_bytes": t.spec.max_output_bytes,
                    },
                    ensure_ascii=False,
                )
                row = session.get(ToolSpecRow, t.spec.name)
                if row is None:
                    row = ToolSpecRow(
                        name=t.spec.name,
                        version=t.spec.version,
                        tier=t.spec.tier,
                        review_state=t.spec.review_state,
                        spec_json=spec_json,
                    )
                else:
                    row.version = t.spec.version
                    row.tier = t.spec.tier
                    row.review_state = t.spec.review_state
                    row.spec_json = spec_json
                session.add(row)
            session.commit()
        return len(self._tools)
