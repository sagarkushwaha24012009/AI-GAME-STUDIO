"""Deterministic FTS5 context retrieval, redaction, and SHA-256 snapshot builder (Ch. 16)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from uags.infra.fs import sha256_bytes
from uags.logging import redact_value
from uags.services.projects.service import ProjectService


class ContextBuilder:
    """Indexes project documentation into SQLite FTS5 and builds redacted context snapshots."""

    def __init__(self, db_path: Path, projects: ProjectService) -> None:
        self.db_path = db_path
        self.projects = projects
        self._ensure_fts_table()

    def _ensure_fts_table(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS project_doc_fts
                USING fts5(project_id UNINDEXED, rel_path, content)
                """
            )
            conn.commit()
        finally:
            conn.close()

    def index_project_docs(self, project_id: str) -> int:
        root = self.projects.get_project_root(project_id)
        docs: list[tuple[str, str]] = []
        for pattern in ("README.md", "Docs/*.md", "Docs/**/*.md", ".uags/*.yaml"):
            for p in sorted(root.glob(pattern)):
                if not p.is_file() or p.stat().st_size > 262_144:
                    continue
                rel = str(p.relative_to(root)).replace("\\", "/")
                try:
                    text = p.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                docs.append((rel, str(redact_value(text))[:16384]))

        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute("DELETE FROM project_doc_fts WHERE project_id = ?", (project_id,))
            for rel, content in docs:
                conn.execute(
                    "INSERT INTO project_doc_fts(project_id, rel_path, content) VALUES (?, ?, ?)",
                    (project_id, rel, content),
                )
            conn.commit()
        finally:
            conn.close()
        return len(docs)

    def search_docs(self, project_id: str, query: str, limit: int = 5) -> list[dict[str, str]]:
        tokens = ["".join(ch for ch in w if ch.isalnum()) for w in query.split()]
        clean_tokens = [t for t in tokens if len(t) >= 2][:6]
        if not clean_tokens:
            return []
        fts_query = " OR ".join(clean_tokens)
        conn = sqlite3.connect(str(self.db_path))
        try:
            cur = conn.execute(
                """
                SELECT rel_path, snippet(project_doc_fts, 2, '[', ']', '...', 24)
                FROM project_doc_fts
                WHERE project_id = ? AND project_doc_fts MATCH ?
                LIMIT ?
                """,
                (project_id, fts_query, limit),
            )
            return [{"rel_path": row[0], "snippet": row[1]} for row in cur.fetchall()]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def build_snapshot(
        self,
        *,
        project_id: str | None,
        objective: str,
        extra: dict[str, Any] | None = None,
        max_chars: int = 12000,
    ) -> tuple[dict[str, Any], str]:
        snapshot: dict[str, Any] = {
            "project": None,
            "doc_snippets": [],
            "files_sample": [],
            "extra": redact_value(extra or {}),
        }
        if project_id:
            proj = self.projects.get_project(project_id)
            snapshot["project"] = {
                "id": proj["id"],
                "name": proj["name"],
                "engine": proj["engine"],
                "template_id": proj["template_id"],
            }
            self.index_project_docs(project_id)
            snapshot["doc_snippets"] = self.search_docs(project_id, objective, limit=5)
            root = self.projects.get_project_root(project_id)
            sample: list[str] = []
            for p in sorted(root.rglob("*")):
                if len(sample) >= 50:
                    break
                rel = p.relative_to(root)
                if any(s in rel.parts for s in (".git", "Library", "Temp", "node_modules")):
                    continue
                if p.is_file():
                    sample.append(str(rel).replace("\\", "/"))
            snapshot["files_sample"] = sample

        redacted = redact_value(snapshot)
        canonical = json.dumps(redacted, sort_keys=True, ensure_ascii=False, default=str)
        if len(canonical) > max_chars:
            canonical = canonical[:max_chars]
        sha = sha256_bytes(canonical.encode("utf-8"))
        return redacted, sha
