"""Redacted diagnostics bundle generator (Ch. 31, Ch. 35)."""

from __future__ import annotations

import json
import platform
import zipfile
from typing import Any

from sqlmodel import desc, select

from uags import __version__
from uags.clock import default_clock
from uags.config import Settings
from uags.domain.audit import AuditRecordView, verify_audit_chain
from uags.infra.db import Database
from uags.infra.memory import ResourceGovernor
from uags.infra.models import AuditEventRow, EngineInstallationRow, JobRow
from uags.logging import redact_value, tail_logs


def build_diagnostics_bundle(
    settings: Settings,
    db: Database,
    governor: ResourceGovernor,
) -> dict[str, Any]:
    """Build a secret-redacted ZIP archive in `settings.bundles_dir`."""
    bundles_dir = settings.bundles_dir
    bundles_dir.mkdir(parents=True, exist_ok=True)
    ts = default_clock.now().strftime("%Y%m%d_%H%M%S")
    out_path = bundles_dir / f"uags_diag_{ts}.zip"

    # Gather safe snapshots
    mem_snap = governor.snapshot()
    db_integrity = db.quick_check()

    with db.read_session() as session:
        recent_jobs = session.exec(select(JobRow).order_by(desc(JobRow.created_at)).limit(25)).all()
        engines = session.exec(select(EngineInstallationRow)).all()
        audit_rows = session.exec(select(AuditEventRow).order_by(AuditEventRow.id)).all()

    audit_views = [
        AuditRecordView(
            id=r.id,
            ts_iso=r.ts.isoformat(),
            actor=r.actor,
            action=r.action,
            subject=r.subject,
            detail_json=r.detail_json,
            prev_hash=r.prev_hash,
            hash=r.hash,
        )
        for r in audit_rows
    ]
    ok, bad_id = verify_audit_chain(audit_views)

    settings_dict = redact_value(settings.model_dump(mode="json"))

    summary = {
        "generated_at": default_clock.now().isoformat(),
        "app_version": __version__,
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "resources": {
            "total_ram_mb": mem_snap.total_mb,
            "available_ram_mb": mem_snap.available_mb,
            "disk_free_gb": mem_snap.disk_free_gb,
            "memory_percent": mem_snap.percent,
        },
        "db_quick_check": db_integrity,
        "audit_chain": {
            "count": len(audit_rows),
            "valid": ok,
            "first_bad_id": bad_id,
            "head_hash": audit_rows[-1].hash if audit_rows else None,
        },
        "engines": [
            {
                "id": e.id,
                "engine": e.engine,
                "version": e.version,
                "probe_status": e.probe_status,
                "exe_path_abs": e.exe_path_abs,
            }
            for e in engines
        ],
        "recent_jobs": [
            {
                "id": j.id,
                "type": j.type,
                "state": j.state,
                "error_code": j.error_code,
                "error_message": redact_value(j.error_message),
                "created_at": j.created_at.isoformat(),
            }
            for j in recent_jobs
        ],
        "config": settings_dict,
    }

    logs = [redact_value(entry) for entry in tail_logs(limit=500)]
    logs_jsonl = "\n".join(json.dumps(item, ensure_ascii=False, default=str) for item in logs)

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("summary.json", json.dumps(summary, indent=2, ensure_ascii=False, default=str))
        zf.writestr("logs_tail.jsonl", logs_jsonl)
        # Also include last ~256 KB of on-disk log file if present, redacted line-by-line
        log_file = settings.logs_dir / "uags-backend.log"
        if log_file.is_file():
            raw = log_file.read_bytes()[-262144:].decode("utf-8", errors="replace")
            redacted_lines = [str(redact_value(line)) for line in raw.splitlines()]
            zf.writestr("uags-backend-tail.log", "\n".join(redacted_lines))

    return {
        "bundle_path": str(out_path),
        "bytes": out_path.stat().st_size,
        "audit_chain_valid": ok,
        "db_quick_check": db_integrity,
    }
