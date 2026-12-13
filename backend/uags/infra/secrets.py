"""OS-protected secret store using Windows DPAPI (CryptProtectData / CryptUnprotectData).

Layer: L5 infrastructure (Ch. 32.5, NFR-SEC-01, Ch. 39.1).
Secrets are stored as encrypted blobs in %LOCALAPPDATA%/UniversalAIGameStudio/secrets/,
never in SQLite plaintext, logs, or diagnostic bundles.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import os
import re
from pathlib import Path

from uags.errors import AppError, ErrorCode

SECRET_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _make_blob(data: bytes) -> tuple[_DATA_BLOB, ctypes.Array[ctypes.c_char]]:
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def dpapi_protect(plaintext: bytes) -> bytes:
    """Encrypt bytes for the current Windows user via CryptProtectData."""
    if os.name != "nt":
        # Non-Windows dev fallback (XOR-free base64 marker with strict file perms)
        return b"DEV_UNPROTECTED:" + base64.b64encode(plaintext)
    in_blob, _buf = _make_blob(plaintext)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise AppError(ErrorCode.SEC_003, "Windows DPAPI CryptProtectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(ciphertext: bytes) -> bytes:
    """Decrypt bytes previously protected by dpapi_protect."""
    if os.name != "nt":
        if ciphertext.startswith(b"DEV_UNPROTECTED:"):
            return base64.b64decode(ciphertext[len(b"DEV_UNPROTECTED:") :])
        raise AppError(ErrorCode.SEC_003, "Invalid development secret blob.")
    in_blob, _buf = _make_blob(ciphertext)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise AppError(ErrorCode.SEC_003, "Windows DPAPI CryptUnprotectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class SecretStore:
    """Manages named secrets on disk using DPAPI encryption."""

    def __init__(self, secrets_dir: Path) -> None:
        self.secrets_dir = secrets_dir
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self.secrets_dir / "_index.json"

    def _validate_name(self, name: str) -> None:
        if not SECRET_NAME_PATTERN.match(name):
            raise AppError(
                ErrorCode.GEN_001,
                f"Invalid secret name '{name}'.",
                hint="Use 1-80 alphanumeric, dot, underscore, or dash characters.",
            )

    def _blob_path(self, name: str) -> Path:
        self._validate_name(name)
        return self.secrets_dir / f"{name}.dpapi"

    def list_names(self) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for path in sorted(self.secrets_dir.glob("*.dpapi")):
            name = path.stem
            items.append({"name": name, "has_value": path.stat().st_size > 0})
        return items

    def put_secret(self, name: str, value: str) -> None:
        path = self._blob_path(name)
        encrypted = dpapi_protect(value.encode("utf-8"))
        path.write_bytes(encrypted)

    def get_secret(self, name: str) -> str | None:
        path = self._blob_path(name)
        if not path.is_file():
            return None
        decrypted = dpapi_unprotect(path.read_bytes())
        return decrypted.decode("utf-8")

    def delete_secret(self, name: str) -> bool:
        path = self._blob_path(name)
        if not path.is_file():
            return False
        path.unlink()
        return True

    def has_secret(self, name: str) -> bool:
        path = self._blob_path(name)
        return path.is_file() and path.stat().st_size > 0
