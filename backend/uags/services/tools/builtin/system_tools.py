"""Built-in safe system resource inspection tool."""

from __future__ import annotations

from typing import Any

from uags.domain.tool import ToolSpec
from uags.infra.memory import ResourceGovernor
from uags.services.tools.registry import ToolRegistry


def register_system_tools(registry: ToolRegistry, governor: ResourceGovernor) -> None:
    def system_resources(_args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
        snap = governor.snapshot()
        return {
            "total_ram_mb": snap.total_mb,
            "available_ram_mb": snap.available_mb,
            "disk_free_gb": snap.disk_free_gb,
            "memory_percent": snap.percent,
        }

    registry.register(
        ToolSpec(
            name="system.resources",
            version="1.0.0",
            title="System Resources",
            tier="safe",
            description="Inspect host RAM, CPU, and disk capacity.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object"},
        ),
        system_resources,
    )
