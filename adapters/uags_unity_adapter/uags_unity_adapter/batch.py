"""Unity headless batchmode argv builder and strict Rule-4 evidence verifier (Ch. 21.3)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from uags.infra.fs import resolve_inside_root, sha256_file
from uags.infra.proc import run_process
from uags_adapter_api.types import ActionResult, EngineInstallation, VerificationArtifact

from uags_unity_adapter.logparse import parse_unity_log


def build_unity_batch_argv(
    exe_path: Path,
    project_root: Path,
    *,
    action: str,
    log_path: Path,
    result_path: Path,
    target_path: Path | None = None,
    test_platform: str = "EditMode",
) -> list[str]:
    argv = [
        str(exe_path),
        "-batchmode",
        "-quit",
        "-nographics",
        "-projectPath",
        str(project_root),
        "-logFile",
        str(log_path),
    ]
    if action == "run_tests":
        argv.extend(["-runTests", "-testPlatform", test_platform, "-testResults", str(result_path)])
    elif action == "build":
        argv.extend([
            "-executeMethod",
            "Uags.Bridge.UagsBridgeEntry.Run",
            "-uagsAction",
            "build",
            "-uagsResultJson",
            str(result_path),
        ])
        if target_path is not None:
            argv.extend(["-uagsOutputPath", str(target_path)])
    else:
        argv.extend([
            "-executeMethod",
            "Uags.Bridge.UagsBridgeEntry.Run",
            "-uagsAction",
            action,
            "-uagsResultJson",
            str(result_path),
        ])
    return argv


async def run_unity_batch(
    *,
    install: EngineInstallation,
    action: str,
    project_root: Path,
    params: dict[str, Any],
    cancel_token: Any = None,
    log_cb: Callable[[str, str], None] | None = None,
) -> ActionResult:
    if not install.exe_path.is_file():
        return ActionResult(
            ok=False,
            engine="unity",
            action=action,
            exit_code=1,
            summary="Unity executable is missing",
            error_code="UAGS-ENG-001",
        )

    evidence_dir = resolve_inside_root(project_root, ".uags/evidence/unity")
    evidence_dir.mkdir(parents=True, exist_ok=True)
    log_file = evidence_dir / f"{action}.log"
    result_json = evidence_dir / f"{action}_result.json"
    out_rel = params.get("output_rel_path")
    target_path = resolve_inside_root(project_root, str(out_rel)) if out_rel else None

    argv = build_unity_batch_argv(
        install.exe_path,
        project_root,
        action=action,
        log_path=log_file,
        result_path=result_json,
        target_path=target_path,
        test_platform=str(params.get("test_platform", "EditMode")),
    )
    proc_res = await run_process(
        argv,
        cwd=project_root,
        timeout_s=int(params.get("timeout_s", 600)),
        cancel_token=cancel_token,
        on_stdout=(lambda line: log_cb("info", line)) if log_cb else None,
        on_stderr=(lambda line: log_cb("warning", line)) if log_cb else None,
    )

    log_text = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else proc_res.stdout
    parsed_log = parse_unity_log(log_text)

    if proc_res.exit_code != 0 or parsed_log.has_failures():
        return ActionResult(
            ok=False,
            engine="unity",
            action=action,
            exit_code=proc_res.exit_code,
            summary="Unity batchmode execution failed or reported compiler/test errors",
            result_data={"log_summary": parsed_log.to_dict()},
            log_path=str(log_file),
            error_code="UAGS-ENG-003",
        )

    # Rule 4 evidence check: result JSON must exist & be valid ok=true for bridge actions
    if not result_json.is_file() or result_json.stat().st_size == 0:
        return ActionResult(
            ok=False,
            engine="unity",
            action=action,
            exit_code=proc_res.exit_code,
            summary="Unity exited 0 but produced no verification result artifact",
            result_data={"log_summary": parsed_log.to_dict()},
            log_path=str(log_file),
            error_code="UAGS-ENG-004",
        )

    artifacts: list[VerificationArtifact] = [
        VerificationArtifact(
            path=str(result_json),
            bytes=result_json.stat().st_size,
            sha256=sha256_file(result_json),
        )
    ]
    parsed_res: dict[str, Any] = {}
    if result_json.suffix == ".json":
        try:
            parsed_res = json.loads(result_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            parsed_res = {}
        if not parsed_res.get("ok"):
            return ActionResult(
                ok=False,
                engine="unity",
                action=action,
                exit_code=proc_res.exit_code,
                summary="Unity bridge result JSON did not report ok=true",
                result_data={"bridge": parsed_res, "log_summary": parsed_log.to_dict()},
                artifacts=artifacts,
                log_path=str(log_file),
                error_code="UAGS-ENG-004",
            )

    if target_path is not None:
        if not target_path.exists() or target_path.stat().st_size == 0:
            return ActionResult(
                ok=False,
                engine="unity",
                action=action,
                exit_code=proc_res.exit_code,
                summary="Expected build artifact missing or zero bytes",
                result_data={"bridge": parsed_res, "log_summary": parsed_log.to_dict()},
                artifacts=artifacts,
                log_path=str(log_file),
                error_code="UAGS-ENG-004",
            )
        artifacts.append(
            VerificationArtifact(
                path=str(target_path),
                bytes=target_path.stat().st_size,
                sha256=sha256_file(target_path),
            )
        )

    return ActionResult(
        ok=True,
        engine="unity",
        action=action,
        exit_code=0,
        summary=f"Unity {action} verified with artifacts",
        result_data={"bridge": parsed_res, "log_summary": parsed_log.to_dict()},
        artifacts=artifacts,
        log_path=str(log_file),
    )
