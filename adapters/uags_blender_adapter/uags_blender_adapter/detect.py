"""Blender binary discovery and `--version` probing (Ch. 22.1)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from uags.infra.proc import run_process
from uags_adapter_api.types import EngineInstallation, ProbeResult


async def detect_blender(extra_paths: list[Path] | None = None) -> list[EngineInstallation]:
    candidates: list[Path] = []
    env_bin = os.environ.get("BLENDER_PATH")
    if env_bin:
        candidates.append(Path(env_bin))
    which = shutil.which("blender")
    if which:
        candidates.append(Path(which))

    win_root = Path(r"C:\Program Files\Blender Foundation")
    if win_root.is_dir():
        for child in sorted(win_root.iterdir()):
            candidates.append(child / "blender.exe")

    for p in (
        Path("/Applications/Blender.app/Contents/MacOS/Blender"),
        Path("/usr/bin/blender"),
    ):
        candidates.append(p)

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
                    engine="blender",
                    version=resolved.parent.name if "Blender" in resolved.parent.name else "unknown",
                    exe_path=resolved,
                    source="scan",
                )
            )
    return installs


async def probe_blender(install: EngineInstallation, capabilities: list[str]) -> ProbeResult:
    if not install.exe_path.is_file():
        return ProbeResult(
            ok=False,
            engine="blender",
            version=install.version,
            detail=f"Blender binary not found at {install.exe_path}",
            unsupported={"reason": "Binary missing; Blender is optional external software"},
        )
    res = await run_process([str(install.exe_path), "--version"], cwd=install.exe_path.parent, timeout_s=15)
    if res.exit_code != 0:
        return ProbeResult(
            ok=False,
            engine="blender",
            version=install.version,
            detail=res.stderr.strip() or "Blender probe failed",
        )
    first_line = res.stdout.strip().splitlines()[0] if res.stdout.strip() else install.version
    return ProbeResult(
        ok=True,
        engine="blender",
        version=first_line,
        detail="Blender headless CLI responsive",
        capabilities=capabilities,
    )
