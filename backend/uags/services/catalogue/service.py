"""Curated offline open-source repository catalogue browser (Ch. 43)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CatalogueService:
    """Queries curated offline repo entries without outbound network calls."""

    def __init__(self, catalogue_path: Path) -> None:
        self.catalogue_path = catalogue_path

    def list_entries(
        self,
        *,
        query: str | None = None,
        engine: str | None = None,
        category: str | None = None,
        tag: str | None = None,
    ) -> dict[str, Any]:
        if not self.catalogue_path.is_file():
            return {"updated_at": None, "entries": []}
        data = json.loads(self.catalogue_path.read_text(encoding="utf-8"))
        entries = list(data.get("entries", []))

        q = query.strip().lower() if query else None
        out = []
        for entry in entries:
            if engine and engine not in entry.get("engines", []):
                continue
            if category and entry.get("category") != category:
                continue
            if tag and tag not in entry.get("tags", []):
                continue
            if q:
                haystack = " ".join(
                    [
                        str(entry.get("name", "")),
                        str(entry.get("summary", "")),
                        " ".join(entry.get("tags", [])),
                        str(entry.get("licence", "")),
                    ]
                ).lower()
                if q not in haystack:
                    continue
            out.append(entry)

        return {
            "updated_at": data.get("updated_at"),
            "note": data.get("note"),
            "entries": out,
        }
