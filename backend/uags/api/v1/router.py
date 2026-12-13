"""Aggregate FastAPI v1 API router."""

from __future__ import annotations

from fastapi import APIRouter

from uags.api.v1 import (
    admin,
    agents,
    approvals,
    assets,
    engines,
    events,
    health,
    jobs,
    projects,
    tools,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(projects.router)
api_router.include_router(jobs.router)
api_router.include_router(approvals.router)
api_router.include_router(events.router)
api_router.include_router(workflows.router)
api_router.include_router(tools.router)
api_router.include_router(engines.router)
api_router.include_router(assets.router)
api_router.include_router(agents.router)
api_router.include_router(admin.router)
