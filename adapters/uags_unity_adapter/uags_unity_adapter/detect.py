"""Unity Editor discovery and binary probing across Windows, macOS, and Linux (Ch. 21.1)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from uags_adapter_api.types import EngineInstallation, ProbeResult

_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+[a-z]\d+|\d+\.\d+\.\d+)")


def infer_unity_version(exe_path: Path) -> str:
    for part in reversed(exe_path.parts):
        m = _VERSION_RE.search(part)
        if m:
            return m.group(1)
    return "6000.x"


async def detect_unity(extra_paths: list[Path] | None = None) -> list[EngineInstallation]:
    candidates: list[Path] = []
    env_bin = os.environ.get("UNITY_EDITOR_PATH")
    if env_bin:
        candidates.append(Path(env_bin))

    hub_roots = [
        Path(r"C:\Program Files\Unity\Hub\Editor"),
        Path(r"C:\Program Files (x86)\Unity\Hub\Editor"),
        Path("/Applications/Unity/Hub/Editor"),
        Path.home() / "Unity/Hub/Editor",
    ]
    for hub in hub_roots:
        if hub.is_dir():
            for child in sorted(hub.iterdir()):
                for sub in (
                    child / "Editor" / "Unity.exe",
                    child / "Unity.app" / "Contents" / "MacOS" / "Unity",
                    child / "Editor" / "Unity",
                ):
                    candidates.append(sub)

    for p in extra_paths or []:
        candidates.append(p)

    seen: set[str] = set()
    installs: list[EngineInstallation] = []
    for cand in candidates:
        if cand.is_file():
            resolved = cand.resolve()
            key = str(resolved).lower()
            if key in seen:
                continue
            seen.add(key)
            installs.append(
                EngineInstallation(
                    engine="unity",
                    version=infer_unity_version(resolved),
                    exe_path=resolved,
                    source="hub_scan",
                )
            )
    return installs


async def probe_unity(install: EngineInstallation, capabilities: list[str]) -> ProbeResult:
    if not install.exe_path.is_file():
        return ProbeResult(
            ok=False,
            engine="unity",
            version=install.version,
            detail=f"Unity Editor binary not found at {install.exe_path}",
            unsupported={"reason": "Binary missing; Unity 6 is optional external software"},
        )
    # Unity Hub Editor binary exists; avoid launching full GUI during passive probe
    return ProbeResult(
        ok=True,
        engine="unity",
        version=install.version,
        detail=f"Unity Editor executable verified at {install.exe_path}",
        capabilities=capabilities,
    )
