"""Blender headless `-b -P` runner and Rule-4 artifact verification (Ch. 22.3)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from uags.infra.fs import resolve_inside_root, sha256_file
from uags.infra.proc import run_process
from uags_adapter_api.types import ActionResult, EngineInstallation, VerificationArtifact

_SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"
_ACTION_SCRIPTS = {
    "scene_inspect": "inspect_scene.py",
    "validate_mesh": "validate_mesh.py",
    "export_gltf": "export_gltf.py",
    "render_preview": "render_preview.py",
}


def build_blender_argv(
    exe_path: Path,
    blend_file: Path,
    script_path: Path,
    result_json: Path,
    output_path: Path | None = None,
) -> list[str]:
    argv = [
        str(exe_path),
        "-b",
        str(blend_file),
        "--python-exit-code",
        "1",
        "-P",
        str(script_path),
        "--",
        "--out-json",
        str(result_json),
    ]
    if output_path is not None:
        argv.extend(["--output", str(output_path)])
    return argv


async def run_blender_action(
    *,
    install: EngineInstallation,
    action: str,
    project_root: Path,
    params: dict[str, Any],
    cancel_token: Any = None,
    log_cb: Callable[[str, str], None] | None = None,
) -> ActionResult:
    script_name = _ACTION_SCRIPTS.get(action)
    if not script_name:
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=2,
            summary=f"Unsupported Blender action {action!r}",
            error_code="UAGS-ENG-002",
        )
    if not install.exe_path.is_file():
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=1,
            summary="Blender executable is missing",
            error_code="UAGS-ENG-001",
        )

    blend_rel = str(params.get("blend_rel_path") or "")
    if not blend_rel:
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=2,
            summary="blend_rel_path parameter is required",
            error_code="UAGS-ENG-002",
        )
    blend_path = resolve_inside_root(project_root, blend_rel)
    if not blend_path.is_file():
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=2,
            summary=f"Blend file {blend_rel!r} does not exist inside project",
            error_code="UAGS-FS-002",
        )

    evidence_dir = resolve_inside_root(project_root, ".uags/evidence/blender")
    evidence_dir.mkdir(parents=True, exist_ok=True)
    result_json = evidence_dir / f"{action}_result.json"
    out_rel = params.get("output_rel_path")
    output_path = resolve_inside_root(project_root, str(out_rel)) if out_rel else None

    argv = build_blender_argv(
        install.exe_path,
        blend_path,
        _SCRIPTS_DIR / script_name,
        result_json,
        output_path=output_path,
    )
    proc_res = await run_process(
        argv,
        cwd=project_root,
        timeout_s=int(params.get("timeout_s", 300)),
        cancel_token=cancel_token,
        on_stdout=(lambda ln: log_cb("info", ln)) if log_cb else None,
        on_stderr=(lambda ln: log_cb("warning", ln)) if log_cb else None,
    )

    if proc_res.exit_code != 0 or not result_json.is_file() or result_json.stat().st_size == 0:
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=proc_res.exit_code,
            summary="Blender action failed or omitted result JSON",
            error_code="UAGS-ENG-003",
        )

    data = json.loads(result_json.read_text(encoding="utf-8"))
    if not data.get("ok"):
        return ActionResult(
            ok=False,
            engine="blender",
            action=action,
            exit_code=proc_res.exit_code,
            summary=f"Blender reported failure: {data.get('error')}",
            result_data=data,
            error_code="UAGS-ENG-003",
        )

    artifacts = [
        VerificationArtifact(
            path=str(result_json),
            bytes=result_json.stat().st_size,
            sha256=sha256_file(result_json),
        )
    ]
    if output_path is not None:
        if not output_path.is_file() or output_path.stat().st_size == 0:
            return ActionResult(
                ok=False,
                engine="blender",
                action=action,
                exit_code=proc_res.exit_code,
                summary="Expected Blender export artifact missing or zero bytes",
                result_data=data,
                artifacts=artifacts,
                error_code="UAGS-ENG-004",
            )
        artifacts.append(
            VerificationArtifact(
                path=str(output_path),
                bytes=output_path.stat().st_size,
                sha256=sha256_file(output_path),
            )
        )

    return ActionResult(
        ok=True,
        engine="blender",
        action=action,
        exit_code=0,
        summary=f"Blender {action} verified",
        result_data=data,
        artifacts=artifacts,
    )
