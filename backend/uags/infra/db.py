"""SQLite WAL database engine, PRAGMA enforcement, single-writer lock, and schema version gate.

Layer: L5 infrastructure (Ch. 8.2, Ch. 8.6, Ch. 8.7, Ch. 39.1).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, event, text
from sqlmodel import Session, SQLModel, create_engine, select

from uags.errors import AppError, ErrorCode
from uags.infra.models import SchemaMetaRow

APP_SCHEMA_VERSION = 1


def is_unc_network_path(path: Path) -> bool:
    """Reject UNC / network share paths because SQLite WAL requires same-host processes."""
    raw = str(path)
    return raw.startswith("\\\\") or raw.startswith("//")


def make_engine(db_path: Path) -> Engine:
    """Create SQLite SQLModel engine configured with WAL, foreign_keys, and busy_timeout."""
    if is_unc_network_path(db_path):
        raise AppError(
            ErrorCode.DB_005,
            "Database path cannot be on a UNC network share.",
            hint="Move UAGS data directory to a local SSD/HDD.",
            details={"path": str(db_path)},
        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 5.0},
        pool_pre_ping=True,
    )

    @event.listens_for(eng, "connect")
    def _apply_pragmas(dbapi_conn, _rec) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA temp_store=MEMORY")
        cur.execute("PRAGMA journal_size_limit=67108864")
        cur.execute("PRAGMA wal_autocheckpoint=1000")
        cur.close()

    return eng


class Database:
    """Manages SQLite connections, serialised writes, integrity checks, and schema gate."""

    def __init__(self, db_path: Path, supported_schema_version: int = APP_SCHEMA_VERSION) -> None:
        self.db_path = db_path
        self.supported_schema_version = supported_schema_version
        self.engine = make_engine(db_path)
        self._write_lock = threading.RLock()

    def create_all_tables(self) -> None:
        """Create schema tables if absent (used in tests or fresh bootstrap alongside Alembic)."""
        SQLModel.metadata.create_all(self.engine)
        with self.write_session() as session:
            meta = session.exec(select(SchemaMetaRow)).first()
            if meta is None:
                session.add(
                    SchemaMetaRow(
                        id=1,
                        schema_version=self.supported_schema_version,
                        alembic_revision="0001_baseline",
                    )
                )

    def quick_check(self) -> str:
        """Run PRAGMA quick_check and raise UAGS-DB-001 on failure."""
        with self.read_session() as session:
            row = session.execute(text("PRAGMA quick_check")).fetchone()
            status = str(row[0]) if row else "unknown"
            if status.lower() != "ok":
                raise AppError(
                    ErrorCode.DB_001,
                    f"Database integrity check failed: {status}",
                    hint="Restore from the latest verified backup or export raw DB for recovery.",
                    details={"result": status},
                )
            return status

    def assert_schema_supported(self) -> int:
        """Refuse to open a database created by a newer schema version (FR-BAK-04)."""
        with self.read_session() as session:
            tbl = session.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'")
            ).fetchone()
            if not tbl:
                return 0
            meta = session.exec(select(SchemaMetaRow).order_by(SchemaMetaRow.id.desc())).first()
            if meta is None:
                return 0
            if meta.schema_version > self.supported_schema_version:
                raise AppError(
                    ErrorCode.DB_001,
                    f"Database schema version {meta.schema_version} is newer than app version {self.supported_schema_version}.",
                    hint="Upgrade Universal AI Game Studio or restore an older compatible backup.",
                    details={
                        "db_schema_version": meta.schema_version,
                        "app_schema_version": self.supported_schema_version,
                    },
                )
            return meta.schema_version

    @contextmanager
    def read_session(self) -> Iterator[Session]:
        with Session(self.engine, expire_on_commit=False) as session:
            yield session

    @contextmanager
    def write_session(self) -> Iterator[Session]:
        """Serialised write session enforcing the one-writer SQLite WAL rule."""
        with self._write_lock:
            with Session(self.engine, expire_on_commit=False) as session:
                try:
                    yield session
                    session.commit()
                except Exception:
                    session.rollback()
                    raise

    def close(self) -> None:
        self.engine.dispose()
