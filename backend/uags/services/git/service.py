"""Git integration with argv-only execution, secret scanning, and approval gates (Ch. 28)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from uags.domain.permission import Actor
from uags.errors import AppError, ErrorCode
from uags.infra.proc import run_process
from uags.services.permissions.audit import AuditService
from uags.services.permissions.gateway import PermissionGateway
from uags.services.projects.service import ProjectService

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


def find_secret_leaks(text: str) -> list[str]:
    """Return pattern descriptions matched inside candidate diff text."""
    hits: list[str] = []
    for pat in _SECRET_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


class GitService:
    """Safe repository operations confined to registered project roots."""

    def __init__(
        self,
        projects: ProjectService,
        permissions: PermissionGateway,
        audit: AuditService,
    ) -> None:
        self.projects = projects
        self.permissions = permissions
        self.audit = audit

    def _git_bin(self) -> str:
        git = shutil.which("git")
        if not git:
            raise AppError(ErrorCode.GIT_001, "git executable was not found on PATH")
        return git

    async def _run_git(self, root: Path, args: list[str], timeout_s: int = 30) -> tuple[int, str, str]:
        git = self._git_bin()
        res = await run_process([git, *args], cwd=root, timeout_s=timeout_s)
        return res.exit_code, res.stdout, res.stderr

    async def status(self, project_id: str) -> dict[str, Any]:
        root = self.projects.get_project_root(project_id)
        if not (root / ".git").exists():
            return {"initialized": False, "branch": None, "changes": [], "clean": True}
        code, out, err = await self._run_git(root, ["status", "--porcelain=v1", "-b"])
        if code != 0:
            raise AppError(ErrorCode.GIT_001, f"git status failed: {err.strip()}")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        branch = lines[0][3:] if lines and lines[0].startswith("## ") else None
        changes = lines[1:] if branch else lines
        return {
            "initialized": True,
            "branch": branch,
            "changes": changes,
            "clean": len(changes) == 0,
        }

    async def diff(self, project_id: str, staged: bool = False) -> dict[str, Any]:
        root = self.projects.get_project_root(project_id)
        if not (root / ".git").exists():
            return {"initialized": False, "diff": ""}
        args = ["diff", "--staged"] if staged else ["diff"]
        code, out, err = await self._run_git(root, args)
        if code != 0:
            raise AppError(ErrorCode.GIT_001, f"git diff failed: {err.strip()}")
        return {"initialized": True, "staged": staged, "diff": out[:65536]}

    async def log(self, project_id: str, limit: int = 20) -> list[dict[str, str]]:
        root = self.projects.get_project_root(project_id)
        if not (root / ".git").exists():
            return []
        safe_limit = max(1, min(limit, 100))
        code, out, _err = await self._run_git(
            root,
            ["log", f"-n{safe_limit}", "--pretty=format:%H\t%an\t%ad\t%s", "--date=iso-strict"],
        )
        if code != 0:
            return []
        entries = []
        for ln in out.splitlines():
            parts = ln.split("\t", 3)
            if len(parts) == 4:
                entries.append(
                    {"sha": parts[0], "author": parts[1], "date": parts[2], "subject": parts[3]}
                )
        return entries

    async def init_repo(self, project_id: str, actor: str = "user") -> dict[str, Any]:
        root = self.projects.get_project_root(project_id)
        code, out, err = await self._run_git(root, ["init"])
        if code != 0:
            raise AppError(ErrorCode.GIT_001, f"git init failed: {err.strip()}")
        await self._run_git(root, ["config", "user.name", "UAGS Local User"])
        await self._run_git(root, ["config", "user.email", "uags@localhost"])
        self.audit.append(actor, "git.init", subject=project_id)
        return {"initialized": True, "output": out.strip()}

    async def commit(
        self,
        project_id: str,
        *,
        message: str,
        paths: list[str] | None = None,
        actor: str = "user",
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        clean_msg = message.strip()
        if not clean_msg:
            raise AppError(ErrorCode.GEN_003, "Commit message cannot be empty")
        decision = self.permissions.authorize(
            actor=Actor(id=actor, kind="agent" if actor.startswith("agent:") else "user"),
            tool_name="git.commit",
            tier="impactive",
            args={"project_id": project_id, "message": clean_msg, "paths": paths or ["."]},
            project_id=project_id,
            approval_id=approval_id,
        )
        if decision.kind != "allow":
            raise AppError(
                ErrorCode.PERM_002,
                decision.reason,
                details={"approval_id": decision.scope.get("approval_id"), "requires_approval": True},
            )

        root = self.projects.get_project_root(project_id)
        add_args = ["add", "--", *(paths if paths else ["."])]
        code, _out, err = await self._run_git(root, add_args)
        if code != 0:
            raise AppError(ErrorCode.GIT_001, f"git add failed: {err.strip()}")

        diff_res = await self.diff(project_id, staged=True)
        leaks = find_secret_leaks(diff_res["diff"])
        if leaks:
            raise AppError(
                ErrorCode.SEC_001,
                "Blocked commit: potential secret material detected in staged diff",
                details={"matched_patterns": len(leaks)},
            )

        code, out, err = await self._run_git(root, ["commit", "-m", clean_msg])
        if code != 0:
            raise AppError(ErrorCode.GIT_001, f"git commit failed: {(err or out).strip()}")

        self.audit.append(
            actor,
            "git.commit",
            subject=project_id,
            detail={"message": clean_msg},
        )
        return {"committed": True, "output": out.strip()}
