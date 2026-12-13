"""Asset manifest, licence gate, and staged import endpoints (Ch. 27)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import (
    RegisterAssetRequest,
    StageImportRequest,
    TransitionAssetRequest,
)

router = APIRouter(tags=["assets"])


@router.get("/projects/{project_id}/assets")
async def list_assets(project_id: str, request: Request, kind: str | None = None):
    c = get_container(request)
    return ok_response(c.assets.list_assets(project_id, kind=kind), request)


@router.post("/projects/{project_id}/assets", status_code=201)
async def register_asset(project_id: str, body: RegisterAssetRequest, request: Request):
    c = get_container(request)
    asset = c.assets.register_asset(
        project_id,
        kind=body.kind,
        name=body.name,
        rel_path=body.rel_path,
        manifest=body.manifest,
        licence=body.licence,
    )
    return ok_response(asset, request)


@router.post("/assets/{asset_id}/transition")
async def transition_asset(asset_id: str, body: TransitionAssetRequest, request: Request):
    c = get_container(request)
    return ok_response(c.assets.transition_state(asset_id, body.state), request)


@router.post("/projects/{project_id}/imports/stage", status_code=201)
async def stage_import(project_id: str, body: StageImportRequest, request: Request):
    c = get_container(request)
    files = [(f.rel_path, f.content_text.encode("utf-8")) for f in body.files]
    return ok_response(c.assets.stage_import(project_id, files), request)


@router.post("/imports/{batch_id}/commit")
async def commit_import(batch_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.assets.commit_import(batch_id), request)


@router.post("/imports/{batch_id}/rollback")
async def rollback_import(batch_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.assets.rollback_import(batch_id), request)
