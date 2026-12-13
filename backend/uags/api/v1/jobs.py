"""Background Jobs, checkpoints, logs, and cancellation endpoints (Ch. 13)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import SubmitJobRequest

router = APIRouter(tags=["jobs"])


@router.get("/jobs")
async def list_jobs(
    request: Request,
    project_id: str | None = None,
    state: str | None = None,
    limit: int = 100,
):
    c = get_container(request)
    return ok_response(c.jobs.list_jobs(project_id=project_id, state=state, limit=limit), request)


@router.post("/jobs", status_code=201)
async def submit_job(body: SubmitJobRequest, request: Request):
    c = get_container(request)
    job = c.jobs.submit(
        body.type,
        params=body.params,
        project_id=body.project_id,
        job_class=body.job_class,
        priority=body.priority,
        estimated_peak_mb=body.estimated_peak_mb,
        timeout_seconds=body.timeout_seconds,
        idempotency_key=body.idempotency_key,
    )
    return ok_response(job, request)


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.jobs.get_job(job_id), request)


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.jobs.cancel(job_id), request)


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.jobs.retry(job_id), request)


@router.get("/jobs/{job_id}/steps")
async def get_job_steps(job_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.jobs.get_steps(job_id), request)


@router.get("/jobs/{job_id}/logs")
async def get_job_logs(job_id: str, request: Request, since_seq: int = 0, limit: int = 500):
    c = get_container(request)
    return ok_response(c.jobs.get_logs(job_id, since_seq=since_seq, limit=limit), request)
