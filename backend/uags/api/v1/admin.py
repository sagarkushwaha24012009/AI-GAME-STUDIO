"""Catalogue, secrets, settings, backups, diagnostics, logs, QA, and build endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import (
    CreateBackupRequest,
    PutSecretRequest,
    RestoreBackupRequest,
    UpdateSettingsRequest,
)
from uags.logging import tail_logs
from uags.services.obs.diagnostics import build_diagnostics_bundle

router = APIRouter(tags=["admin"])


@router.get("/catalogue")
async def list_catalogue(
    request: Request,
    q: str | None = None,
    engine: str | None = None,
    category: str | None = None,
    tag: str | None = None,
):
    c = get_container(request)
    return ok_response(
        c.catalogue.list_entries(query=q, engine=engine, category=category, tag=tag),
        request,
    )


@router.get("/secrets")
async def list_secrets(request: Request):
    c = get_container(request)
    return ok_response({"names": c.secrets.list_names()}, request)


@router.post("/secrets", status_code=201)
async def put_secret(body: PutSecretRequest, request: Request):
    c = get_container(request)
    c.secrets.put_secret(body.name, body.value)
    c.audit.append("user", "secret.stored", subject=body.name)
    return ok_response({"name": body.name, "stored": True}, request)


@router.delete("/secrets/{name}")
async def delete_secret(name: str, request: Request):
    c = get_container(request)
    deleted = c.secrets.delete_secret(name)
    c.audit.append("user", "secret.deleted", subject=name, detail={"existed": deleted})
    return ok_response({"name": name, "deleted": deleted}, request)


@router.get("/settings")
async def get_settings(request: Request):
    c = get_container(request)
    return ok_response(
        {
            "network_allowed": c.settings.network_allowed,
            "default_provider": "null",
            "default_route": c.settings.providers.default_route,
            "ollama_base_url": "http://127.0.0.1:11434",
            "workspace_roots": [str(r) for r in c.settings.workspace.roots],
            "log_level": c.settings.log_level,
            "heavy_slots": c.settings.limits.heavy_slots,
            "memory_floor_mb": c.settings.limits.memory_floor_mb,
        },
        request,
    )


@router.patch("/settings")
async def update_settings(body: UpdateSettingsRequest, request: Request):
    c = get_container(request)
    if body.network_enabled is not None:
        c.settings.providers.network_enabled = body.network_enabled
    c.audit.append("user", "settings.updated", detail=body.model_dump(exclude_none=True))
    return await get_settings(request)


@router.get("/backups")
async def list_backups(request: Request, limit: int = 50):
    c = get_container(request)
    return ok_response(c.backups.list_backups(limit=limit), request)


@router.post("/backups", status_code=201)
async def create_backup(body: CreateBackupRequest, request: Request):
    c = get_container(request)
    return ok_response(c.backups.create_backup(kind=body.kind, reason=body.reason), request)


@router.post("/backups/{backup_id}/verify")
async def verify_backup(backup_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.backups.verify_backup(backup_id), request)


@router.post("/backups/{backup_id}/restore")
async def restore_backup(backup_id: str, body: RestoreBackupRequest, request: Request):
    c = get_container(request)
    return ok_response(
        c.backups.restore_backup(backup_id, confirm_text=body.confirm_text),
        request,
    )


@router.post("/diagnostics/bundle")
async def create_diagnostics_bundle(request: Request):
    c = get_container(request)
    res = build_diagnostics_bundle(c.settings, c.db, c.governor)
    c.audit.append("user", "diagnostics.bundle_created", detail={"bytes": res["bytes"]})
    return ok_response(res, request)


@router.get("/logs")
async def get_logs(
    request: Request,
    limit: int = 200,
    level: str | None = None,
    job_id: str | None = None,
):
    return ok_response(tail_logs(limit=limit, level=level, job_id=job_id), request)


@router.get("/projects/{project_id}/qa/runs")
async def list_qa_runs(project_id: str, request: Request, limit: int = 50):
    c = get_container(request)
    return ok_response(c.qa.list_test_runs(project_id, limit=limit), request)


@router.get("/projects/{project_id}/builds")
async def list_builds(project_id: str, request: Request, limit: int = 50):
    c = get_container(request)
    return ok_response(c.qa.list_builds(project_id, limit=limit), request)
