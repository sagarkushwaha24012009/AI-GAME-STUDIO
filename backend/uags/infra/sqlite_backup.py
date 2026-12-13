"""SQLite online backup and verified restore mechanics (Ch. 8.8, Ch. 35.2, Ch. 35.4).

Layer: L5 infrastructure.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from uags.errors import AppError, ErrorCode
from uags.infra.fs import sha256_file


def backup_sqlite_db(src_db: Path, dest_dir: Path, prefix: str = "uags") -> dict[str, Any]:
    """Create a consistent WAL-safe SQLite backup using sqlite3.Connection.backup and verify integrity."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = dest_dir / f"{prefix}-{stamp}.sqlite3"
    # Avoid overwriting if two backups happen within the same second
    counter = 1
    while dest.exists():
        dest = dest_dir / f"{prefix}-{stamp}-{counter}.sqlite3"
        counter += 1
    tmp_dest = dest.with_suffix(".sqlite3.tmp")

    src_con = sqlite3.connect(str(src_db))
    dst_con = sqlite3.connect(str(tmp_dest))
    try:
        src_con.backup(dst_con)
    except Exception as exc:
        dst_con.close()
        src_con.close()
        tmp_dest.unlink(missing_ok=True)
        raise AppError(
            ErrorCode.BAK_001,
            f"SQLite online backup failed: {exc}",
            hint="Check disk space and retry when the database is less busy.",
        ) from exc
    finally:
        dst_con.close()
        src_con.close()

    os.replace(tmp_dest, dest)
    integrity = verify_sqlite_backup(dest)
    sha = sha256_file(dest)
    return {
        "path": str(dest),
        "bytes": dest.stat().st_size,
        "sha256": sha,
        "integrity": integrity,
        "created_at": stamp,
    }


def verify_sqlite_backup(backup_path: Path, expected_sha256: str | None = None) -> str:
    """Verify checksum (if provided) and PRAGMA integrity_check on a backup copy."""
    if not backup_path.is_file():
        raise AppError(
            ErrorCode.BAK_001,
            f"Backup file not found: {backup_path}",
            hint="Select an existing backup file.",
        )
    if expected_sha256:
        actual = sha256_file(backup_path)
        if actual != expected_sha256:
            raise AppError(
                ErrorCode.BAK_001,
                "Backup checksum mismatch; file may be corrupt.",
                hint="Choose another backup or inspect disk health.",
                details={"expected": expected_sha256, "actual": actual},
            )
    try:
        con = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
        try:
            row = con.execute("PRAGMA integrity_check").fetchone()
            status = str(row[0]) if row else "failed"
            if status.lower() != "ok":
                raise AppError(
                    ErrorCode.BAK_001,
                    f"Backup integrity_check failed: {status}",
                    hint="This backup is corrupt; select an earlier verified backup.",
                )
            return status
        finally:
            con.close()
    except sqlite3.DatabaseError as exc:
        raise AppError(
            ErrorCode.BAK_001,
            f"Backup file is not a valid SQLite database: {exc}",
            hint="This backup is corrupt; select an earlier verified backup.",
        ) from exc
