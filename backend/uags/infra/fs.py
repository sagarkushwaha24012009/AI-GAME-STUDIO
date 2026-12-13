"""Safe filesystem primitives: path canonicalisation, containment, atomic writes, and SHA-256.

Layer: L5 infrastructure (Ch. 19.5, Ch. 32.3 T4, Ch. 39.1).
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from uags.errors import AppError, ErrorCode

WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

ILLEGAL_WIN_CHARS = re.compile(r'[:*?"<>|]')


def resolve_inside_root(root: Path, rel: str) -> Path:
    """Resolve a relative path strictly inside root, blocking traversal and Windows traps."""
    if not rel or not isinstance(rel, str):
        raise AppError(
            ErrorCode.SEC_001,
            "Empty or non-string path rejected.",
            hint="Provide a relative path inside the project root.",
        )
    if "\x00" in rel:
        raise AppError(
            ErrorCode.SEC_001,
            "Null byte in path rejected.",
            hint="Remove invalid characters from path.",
        )
    if rel.startswith("\\\\") or rel.startswith("//") or rel.startswith("/"):
        raise AppError(
            ErrorCode.SEC_001,
            "Absolute or UNC path rejected.",
            hint="Use a relative path inside the project root.",
            details={"rel_path": rel},
        )
    if len(rel) >= 2 and rel[1] == ":" or rel.startswith("\\\\?\\"):
        raise AppError(
            ErrorCode.SEC_001,
            "Drive-qualified or extended path rejected.",
            hint="Use a relative path inside the project root.",
            details={"rel_path": rel},
        )
    if ILLEGAL_WIN_CHARS.search(rel):
        raise AppError(
            ErrorCode.SEC_001,
            "Illegal Windows path character or NTFS alternate data stream rejected.",
            hint="Remove characters : * ? \" < > | from path.",
            details={"rel_path": rel},
        )

    normalized_parts = rel.replace("\\", "/").split("/")
    for part in normalized_parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise AppError(
                ErrorCode.SEC_001,
                "Parent directory traversal ('..') is forbidden.",
                hint="Use a path inside the project root.",
                details={"rel_path": rel},
            )
        if part.endswith(" ") or part.endswith("."):
            raise AppError(
                ErrorCode.SEC_001,
                "Trailing space or dot in path segment is forbidden on Windows.",
                hint="Rename the file/folder without trailing dots or spaces.",
                details={"rel_path": rel},
            )
        stem = part.split(".")[0].upper()
        if stem in WINDOWS_RESERVED_NAMES:
            raise AppError(
                ErrorCode.SEC_001,
                f"Windows reserved device name '{stem}' is forbidden.",
                hint="Choose a non-reserved filename.",
                details={"rel_path": rel},
            )

    root_resolved = root.resolve()
    candidate = (root_resolved / rel).resolve(strict=False)
    root_prefix = str(root_resolved).rstrip("\\/").lower() + os.sep
    cand_lower = str(candidate).lower()
    if cand_lower != str(root_resolved).lower() and not cand_lower.startswith(root_prefix):
        raise AppError(
            ErrorCode.SEC_001,
            "Path escapes the project root.",
            hint="Use a path inside the project directory.",
            details={"rel_path": rel},
        )

    # Reject symlinks / junctions anywhere between candidate and root
    current = candidate
    while True:
        if current.exists() and current.is_symlink():
            raise AppError(
                ErrorCode.SEC_001,
                "Symlink or junction in path is forbidden.",
                hint="Do not follow symlinks inside project roots.",
                details={"rel_path": rel},
            )
        if current == root_resolved or current.parent == current:
            break
        current = current.parent

    return candidate


def atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write bytes atomically via temp file + flush + fsync + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    try:
        with tmp_path.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
    except OSError as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise AppError(
            ErrorCode.GEN_008,
            f"Atomic file write failed: {exc}",
            hint="Check disk space and file permissions.",
            details={"path": str(target)},
        ) from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
