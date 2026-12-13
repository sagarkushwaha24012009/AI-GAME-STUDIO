"""Projects, templates, and Git endpoints (Ch. 8, Ch. 28, Ch. 34)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import (
    CreateProjectRequest,
    DeleteProjectRequest,
    GitCommitRequest,
    UpdateProjectRequest,
)

router = APIRouter(tags=["projects"])


@router.get("/templates")
async def list_templates(request: Request):
    c = get_container(request)
    return ok_response(c.templates.list_templates(), request)


@router.get("/projects")
async def list_projects(request: Request, include_archived: bool = False):
    c = get_container(request)
    return ok_response(c.projects.list_projects(include_archived=include_archived), request)


@router.post("/projects", status_code=201)
async def create_project(body: CreateProjectRequest, request: Request):
    c = get_container(request)
    proj = c.projects.create_project(
        name=body.name,
        engine=body.engine,
        engine_version=body.engine_version,
        root_path=body.root_path,
        template_id=body.template_id,
        workspace_mode=body.workspace_mode,
        notes=body.notes,
    )
    return ok_response(proj, request)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.projects.get_project(project_id), request)


@router.patch("/projects/{project_id}")
async def update_project(project_id: str, body: UpdateProjectRequest, request: Request):
    c = get_container(request)
    proj = c.projects.update_project(
        project_id,
        name=body.name,
        notes=body.notes,
        state=body.state,
        engine_version=body.engine_version,
    )
    return ok_response(proj, request)


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, body: DeleteProjectRequest, request: Request):
    c = get_container(request)
    res = c.projects.delete_project(
        project_id,
        confirm_name=body.confirm_name,
        delete_files=body.delete_files,
    )
    return ok_response(res, request)


@router.get("/projects/{project_id}/git/status")
async def git_status(project_id: str, request: Request):
    c = get_container(request)
    return ok_response(await c.git.status(project_id), request)


@router.get("/projects/{project_id}/git/diff")
async def git_diff(project_id: str, request: Request, staged: bool = False):
    c = get_container(request)
    return ok_response(await c.git.diff(project_id, staged=staged), request)


@router.get("/projects/{project_id}/git/log")
async def git_log(project_id: str, request: Request, limit: int = 20):
    c = get_container(request)
    return ok_response(await c.git.log(project_id, limit=limit), request)


@router.post("/projects/{project_id}/git/init")
async def git_init(project_id: str, request: Request):
    c = get_container(request)
    return ok_response(await c.git.init_repo(project_id), request)


@router.post("/projects/{project_id}/git/commit")
async def git_commit(project_id: str, body: GitCommitRequest, request: Request):
    c = get_container(request)
    res = await c.git.commit(
        project_id,
        message=body.message,
        paths=body.paths,
        approval_id=body.approval_id,
    )
    return ok_response(res, request)
