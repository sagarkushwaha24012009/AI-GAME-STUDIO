"""Health handshake and system status endpoints (Ch. 11, Ch. 31)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from uags import __version__
from uags.api.deps import get_container, ok_response

router = APIRouter(tags=["system"])


@router.get("/health/handshake")
async def auth_handshake(request: Request):
    c = get_container(request)
    snap = c.governor.snapshot()
    return ok_response(
        {
            "authenticated": True,
            "version": __version__,
            "schema_version": c.db.supported_schema_version,
            "resources": {
                "total_ram_mb": snap.total_mb,
                "available_ram_mb": snap.available_mb,
                "disk_free_gb": snap.disk_free_gb,
                "cpu_percent": snap.percent,
            },
            "config_warnings": c.config_warnings,
        },
        request,
    )


@router.get("/system/status")
async def system_status(request: Request):
    c = get_container(request)
    snap = c.governor.snapshot()
    audit_check = c.audit.verify_chain()
    return ok_response(
        {
            "version": __version__,
            "network_allowed": c.settings.network_allowed,
            "data_dir": str(c.settings.data_dir),
            "workspace_roots": [str(r) for r in c.settings.workspace.roots],
            "resources": {
                "total_ram_mb": snap.total_mb,
                "available_ram_mb": snap.available_mb,
                "disk_free_gb": snap.disk_free_gb,
                "cpu_percent": snap.percent,
                "memory_floor_mb": c.settings.limits.memory_floor_mb,
                "heavy_slots": c.settings.limits.heavy_slots,
            },
            "db_integrity": c.db.quick_check(),
            "audit_chain_valid": audit_check["ok"],
            "audit_count": audit_check["count"],
        },
        request,
    )
