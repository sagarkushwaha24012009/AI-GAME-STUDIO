"""Approvals, temporary Grants, and Audit hash-chain endpoints (Ch. 18)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags.api.deps import get_container, ok_response
from uags.api.schemas import CreateGrantRequest, ResolveApprovalRequest

router = APIRouter(tags=["permissions"])


@router.get("/approvals")
async def list_approvals(request: Request, state: str | None = None, limit: int = 100):
    c = get_container(request)
    return ok_response(c.approvals.list_approvals(state=state, limit=limit), request)


@router.post("/approvals/{approval_id}/resolve")
async def resolve_approval(approval_id: str, body: ResolveApprovalRequest, request: Request):
    c = get_container(request)
    res = c.approvals.resolve_approval(
        approval_id,
        decision=body.decision,
        reason=body.reason,
        grant_minutes=body.grant_minutes,
    )
    return ok_response(res, request)


@router.get("/grants")
async def list_grants(request: Request, active_only: bool = True):
    c = get_container(request)
    return ok_response(c.approvals.list_grants(active_only=active_only), request)


@router.post("/grants", status_code=201)
async def create_grant(body: CreateGrantRequest, request: Request):
    c = get_container(request)
    g = c.approvals.create_grant(
        actor=body.actor,
        tool=body.tool,
        duration_minutes=body.duration_minutes,
        project_id=body.project_id,
        scope=body.scope,
        reason=body.reason,
    )
    return ok_response(g, request)


@router.post("/grants/{grant_id}/revoke")
async def revoke_grant(grant_id: str, request: Request):
    c = get_container(request)
    return ok_response(c.approvals.revoke_grant(grant_id), request)


@router.get("/audit")
async def list_audit_events(
    request: Request,
    limit: int = 200,
    action: str | None = None,
    actor: str | None = None,
):
    c = get_container(request)
    return ok_response(c.audit.list_events(limit=limit, action=action, actor=actor), request)


@router.get("/audit/verify")
async def verify_audit_chain(request: Request):
    c = get_container(request)
    return ok_response(c.audit.verify_chain(), request)
