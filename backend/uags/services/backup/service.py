"""Backup, verify, and safe restore service with pre-restore safety snapshots (Ch. 35)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from sqlmodel import desc, select

from uags.clock import Clock, default_clock
from uags.config import Settings
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.models import BackupRow
from uags.infra.sqlite_backup import backup_sqlite_db, verify_sqlite_backup
from uags.services.obs.events import EventBus
from uags.services.permissions.audit import AuditService


class BackupService:
    """Manages SQLite online backups and verified restore flows."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        audit: AuditService,
        events: EventBus | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.audit = audit
        self.events = events
        self.clock = clock or default_clock

    def create_backup(
        self,
        *,
        kind: str = "manual",
        reason: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        info = backup_sqlite_db(
            self.settings.db_path,
            self.settings.backups_dir,
            prefix=f"uags_{kind}",
        )
        row = BackupRow(
            id=new_uuid(),
            path=info["path"],
            bytes=int(info["bytes"]),
            sha256=info["sha256"],
            integrity=info["integrity"],
            schema_version=self.db.supported_schema_version,
            kind=kind,
            reason=reason,
            created_at=self.clock.now(),
        )
        with self.db.write_session() as session:
            session.add(row)
            session.commit()
            session.refresh(row)

        self.audit.append(
            actor,
            "backup.created",
            subject=row.id,
            detail={"kind": kind, "sha256": row.sha256, "bytes": row.bytes},
        )
        out = self._serialize(row)
        if self.events:
            self.events.publish("backup.created", out)
        return out

    def list_backups(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            rows = session.exec(
                select(BackupRow).order_by(desc(BackupRow.created_at)).limit(limit)
            ).all()
        return [self._serialize(r) for r in rows]

    def verify_backup(self, backup_id: str, actor: str = "user") -> dict[str, Any]:
        with self.db.read_session() as session:
            row = session.get(BackupRow, backup_id)
            if row is None:
                raise AppError(ErrorCode.BAK_001, f"Backup {backup_id!r} not found")
            bpath = Path(row.path)
            expected_sha = row.sha256

        sha = verify_sqlite_backup(bpath, expected_sha256=expected_sha)
        self.audit.append(actor, "backup.verified", subject=backup_id, detail={"sha256": sha})
        return {"id": backup_id, "ok": True, "sha256": sha, "integrity": "ok"}

    def restore_backup(
        self,
        backup_id: str,
        *,
        confirm_text: str,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Verify target backup, take a pre-restore safety snapshot, and restore DB."""
        if confirm_text != "RESTORE":
            raise AppError(
                ErrorCode.GEN_003,
                "Typed confirmation must equal 'RESTORE' to restore database",
            )
        with self.db.read_session() as session:
            row = session.get(BackupRow, backup_id)
            if row is None:
                raise AppError(ErrorCode.BAK_001, f"Backup {backup_id!r} not found")
            target_path = Path(row.path)
            expected_sha = row.sha256
            target_schema = row.schema_version

        if target_schema > self.db.supported_schema_version:
            raise AppError(
                ErrorCode.DB_002,
                f"Backup schema version {target_schema} is newer than supported v{self.db.supported_schema_version}",
            )

        # Verify before touching live DB
        verify_sqlite_backup(target_path, expected_sha256=expected_sha)

        # Create pre-restore safety snapshot
        safety = self.create_backup(kind="pre_restore", reason=f"Before restoring {backup_id}", actor=actor)

        # Close active connections, swap DB file, and remove stale WAL/SHM sidecars
        db_path = self.settings.db_path
        with self.db._write_lock:  # serialize against other writers
            self.db.engine.dispose()
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{db_path}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()
            tmp_restore = db_path.with_suffix(".restore.tmp")
            shutil.copy2(target_path, tmp_restore)
            tmp_restore.replace(db_path)
            # Re-open engine cleanly
            from uags.infra.db import make_engine

            self.db.engine = make_engine(db_path)
            self.db.quick_check()

        self.audit.append(
            actor,
            "backup.restored",
            subject=backup_id,
            detail={"pre_restore_backup_id": safety["id"]},
        )
        if self.events:
            self.events.publish("backup.restored", {"backup_id": backup_id, "safety_backup_id": safety["id"]})
        return {
            "restored_backup_id": backup_id,
            "safety_backup_id": safety["id"],
            "integrity": self.db.quick_check(),
        }

    @staticmethod
    def _serialize(row: BackupRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "path": row.path,
            "bytes": row.bytes,
            "sha256": row.sha256,
            "integrity": row.integrity,
            "schema_version": row.schema_version,
            "kind": row.kind,
            "reason": row.reason,
            "created_at": row.created_at.isoformat(),
        }
