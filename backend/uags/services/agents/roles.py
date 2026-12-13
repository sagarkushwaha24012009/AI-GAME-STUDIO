"""Agent role registry synced with `presets/agent_roles.yaml` and SQLite `agent_role` table (Ch. 14)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from uags.domain.agent import AgentRole, Budget
from uags.errors import AppError, ErrorCode
from uags.infra.db import Database
from uags.infra.models import AgentRoleRow


class RoleRegistry:
    """Loads specialist role definitions and maintains least-privilege allowlists."""

    def __init__(self, preset_path: Path, db: Database) -> None:
        self.preset_path = preset_path
        self.db = db
        self.global_rules: str = ""
        self._roles: dict[str, AgentRole] = {}
        self.reload()

    def reload(self) -> None:
        if not self.preset_path.is_file():
            self._roles = {}
            return
        data = yaml.safe_load(self.preset_path.read_text(encoding="utf-8")) or {}
        self.global_rules = str(data.get("global_rules") or "").strip()
        roles: dict[str, AgentRole] = {}
        for item in data.get("roles", []):
            rid = str(item["id"])
            roles[rid] = AgentRole(
                id=rid,
                title=str(item["title"]),
                purpose=str(item["purpose"]),
                grants=tuple(str(t) for t in item.get("allowed_tools", [])),
                prompt_version=1,
                prompt_text=f"{self.global_rules}\n\nRole: {item['title']}\nPurpose: {item['purpose']}",
                default_budget=Budget(max_input_tokens=12_000, max_output_tokens=4_000, wall_clock_minutes=3, max_tool_calls=12),
            )
        self._roles = roles
        self._sync_db()

    def _sync_db(self) -> None:
        with self.db.write_session() as session:
            for role in self._roles.values():
                row = session.get(AgentRoleRow, role.id)
                if row is None:
                    row = AgentRoleRow(
                        id=role.id,
                        title=role.title,
                        purpose=role.purpose,
                        grants_json=json.dumps(list(role.grants)),
                        prompt_version=role.prompt_version,
                        enabled=True,
                    )
                else:
                    row.title = role.title
                    row.purpose = role.purpose
                    row.grants_json = json.dumps(list(role.grants))
                session.add(row)
            session.commit()

    def list_roles(self) -> list[dict[str, Any]]:
        return [
            {
                "id": r.id,
                "title": r.title,
                "purpose": r.purpose,
                "allowed_tools": list(r.grants),
            }
            for r in self._roles.values()
        ]

    def get(self, role_id: str) -> AgentRole:
        role = self._roles.get(role_id)
        if role is None:
            raise AppError(ErrorCode.GEN_004, f"Agent role {role_id!r} not found")
        return role

    def ids(self) -> set[str]:
        return set(self._roles.keys())
