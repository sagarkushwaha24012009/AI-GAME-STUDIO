"""Registration entrypoint for all built-in tools."""

from __future__ import annotations

from uags.infra.memory import ResourceGovernor
from uags.services.git.service import GitService
from uags.services.projects.service import ProjectService
from uags.services.tools.builtin.fs_read import register_fs_read_tools
from uags.services.tools.builtin.fs_write import register_fs_write_tools
from uags.services.tools.builtin.git_tools import register_git_tools
from uags.services.tools.builtin.project_tools import register_project_tools
from uags.services.tools.builtin.system_tools import register_system_tools
from uags.services.tools.registry import ToolRegistry


def register_all_builtin_tools(
    registry: ToolRegistry,
    *,
    projects: ProjectService,
    governor: ResourceGovernor,
    git: GitService,
) -> None:
    register_fs_read_tools(registry, projects)
    register_fs_write_tools(registry, projects)
    register_project_tools(registry, projects)
    register_system_tools(registry, governor)
    register_git_tools(registry, git)
