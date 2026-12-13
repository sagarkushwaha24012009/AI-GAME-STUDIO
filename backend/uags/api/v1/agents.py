"""Agent roles, runs, and AI Provider configuration endpoints (Ch. 14, Ch. 15)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import RunAgentRequest, UpsertProviderRequest

router = APIRouter(tags=["agents"])


@router.get("/agents/roles")
async def list_roles(request: Request):
    c = get_container(request)
    return ok_response(c.roles.list_roles(), request)


@router.get("/agents/runs")
async def list_agent_runs(request: Request, project_id: str | None = None, limit: int = 50):
    c = get_container(request)
    return ok_response(c.agents.list_runs(project_id=project_id, limit=limit), request)


@router.get("/agents/runs/{run_id}")
async def get_agent_run(run_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.agents.get_run(run_id), request)


@router.post("/agents/runs", status_code=201)
async def run_agent(body: RunAgentRequest, request: Request):
    c = get_container(request)
    res = await c.agents.run(
        role_id=body.role_id,
        objective=body.objective,
        project_id=body.project_id,
        provider_id=body.provider_id,
        model=body.model,
    )
    return ok_response(res, request)


@router.get("/providers")
async def list_providers(request: Request):
    c = get_container(request)
    return ok_response(c.providers.list_providers(), request)


@router.post("/providers")
async def upsert_provider(body: UpsertProviderRequest, request: Request):
    c = get_container(request)
    res = c.providers.upsert_provider(
        provider_id=body.id,
        kind=body.kind,
        display_name=body.display_name,
        base_url=body.base_url,
        secret_ref=body.secret_ref,
        models=body.models,
        default_model=body.default_model,
        enabled=body.enabled,
        cost_policy=body.cost_policy,
        max_tokens_per_day=body.max_tokens_per_day,
    )
    return ok_response(res, request)


@router.post("/providers/{provider_id}/health")
async def probe_provider(provider_id: str, request: Request):
    c = get_container(request)
    prov = c.providers.resolve_provider(provider_id)
    return ok_response(await prov.health(), request)
