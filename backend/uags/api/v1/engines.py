"""Engine adapter discovery, project inspection, and headless action job launch endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import EngineActionRequest, RegisterEngineRequest
from uags.domain.permission import Actor
from uags.errors import AppError, ErrorCode

router = APIRouter(tags=["engines"])


@router.get("/engines")
async def list_adapters(request: Request):
    c = get_container(request)
    return ok_response(c.adapters.list_adapters(), request)


@router.get("/engines/installations")
async def list_installations(request: Request):
    c = get_container(request)
    return ok_response(c.adapters.list_installations(), request)


@router.post("/engines/scan")
async def scan_engines(request: Request):
    c = get_container(request)
    res = await c.adapters.detect_all()
    return ok_response(res, request)


@router.post("/engines/register")
async def register_engine(body: RegisterEngineRequest, request: Request):
    c = get_container(request)
    res = await c.adapters.register_manual_path(body.engine, body.exe_path)
    return ok_response(res, request)


@router.get("/projects/{project_id}/engine-inspect")
async def inspect_project_engine(project_id: str, request: Request):
    c = get_container(request)
    return ok_response(await c.adapters.inspect_project(project_id), request)


@router.post("/projects/{project_id}/engine-action", status_code=202)
async def trigger_engine_action(project_id: str, body: EngineActionRequest, request: Request):
    c = get_container(request)
    c.projects.get_project(project_id)
    approval_id = body.params.get("approval_id")
    decision = c.permissions.authorize(
        actor=Actor(id="user", kind="user"),
        tool_name=f"engine.{body.engine}.{body.action}",
        tier="impactive",
        args={"project_id": project_id, "engine": body.engine, "action": body.action},
        project_id=project_id,
        approval_id=approval_id,
    )
    if decision.kind != "allow":
        raise AppError(
            ErrorCode.PERM_002,
            decision.reason,
            details={"approval_id": decision.scope.get("approval_id"), "requires_approval": True},
        )
    job = c.jobs.submit(
        "engine.run",
        project_id=project_id,
        job_class="heavy",
        estimated_peak_mb=int(body.params.get("estimated_peak_mb", 1024)),
        params={
            "project_id": project_id,
            "engine": body.engine,
            "action": body.action,
            "installation_id": body.installation_id,
            **body.params,
        },
    )
    return ok_response(job, request)
