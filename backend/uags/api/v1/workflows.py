"""DAG Workflow CRUD, validation, dry-run, publishing, and job launch endpoints (Ch. 12)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import (
    CreateWorkflowRequest,
    PublishWorkflowRequest,
    RunWorkflowRequest,
    UpdateWorkflowRequest,
    ValidateWorkflowRequest,
)

router = APIRouter(tags=["workflows"])


@router.get("/workflows")
async def list_workflows(request: Request, project_id: str | None = None):
    c = get_container(request)
    return ok_response(c.workflows.list_workflows(project_id=project_id), request)


@router.post("/workflows", status_code=201)
async def create_workflow(body: CreateWorkflowRequest, request: Request):
    c = get_container(request)
    wf = c.workflows.create_workflow(
        name=body.name,
        draft=body.draft,
        project_id=body.project_id,
        workflow_id=body.id,
    )
    return ok_response(wf, request)


@router.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.workflows.get_workflow(workflow_id), request)


@router.put("/workflows/{workflow_id}")
async def update_workflow(workflow_id: str, body: UpdateWorkflowRequest, request: Request):
    c = get_container(request)
    wf = c.workflows.update_draft(workflow_id, draft=body.draft, name=body.name)
    return ok_response(wf, request)


@router.post("/workflows/validate")
async def validate_workflow_endpoint(body: ValidateWorkflowRequest, request: Request):
    c = get_container(request)
    return ok_response(c.workflows.validate_payload(body.draft), request)


@router.post("/workflows/dry-run")
async def dry_run_workflow_endpoint(body: ValidateWorkflowRequest, request: Request):
    c = get_container(request)
    return ok_response(c.workflows.dry_run_payload(body.draft), request)


@router.post("/workflows/{workflow_id}/publish")
async def publish_workflow(workflow_id: str, body: PublishWorkflowRequest, request: Request):
    c = get_container(request)
    return ok_response(c.workflows.publish(workflow_id, note=body.note), request)


@router.post("/workflows/{workflow_id}/run", status_code=202)
async def run_workflow(workflow_id: str, body: RunWorkflowRequest, request: Request):
    c = get_container(request)
    c.workflows.get_workflow(workflow_id)
    job = c.jobs.submit(
        "workflow.run",
        project_id=body.project_id,
        job_class="light",
        params={
            "workflow_id": workflow_id,
            "version": body.version,
            "approval_id": body.approval_id,
        },
    )
    return ok_response(job, request)
