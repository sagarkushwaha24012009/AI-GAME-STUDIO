"""C1-C10 adapter conformance verification suite helper (Ch. 24)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from uags_adapter_api.protocol import EngineAdapter
from uags_adapter_api.types import ActionResult, EngineInstallation, ProbeResult


async def run_conformance_checks(adapter: EngineAdapter, sample_project: Path) -> dict[str, Any]:
    """Run baseline C1-C6 engine-neutral conformance checks on an adapter."""
    assert isinstance(adapter, EngineAdapter), "C1: must satisfy EngineAdapter protocol"
    installs = await adapter.detect([])
    assert isinstance(installs, list), "C2: detect() must return list[EngineInstallation]"

    fake_install = EngineInstallation(
        engine=adapter.engine,
        version="0.0.0",
        exe_path=sample_project / "nonexistent_engine_binary",
        source="conformance_test",
    )
    probe_res = await adapter.probe(fake_install)
    assert isinstance(probe_res, ProbeResult)
    assert probe_res.ok is False, "C3: probing missing binary must return ok=False cleanly"

    inspected = await adapter.inspect_project(sample_project)
    assert isinstance(inspected, dict), "C4: inspect_project() must return dict"

    issues = await adapter.validate_project(sample_project)
    assert isinstance(issues, list), "C5: validate_project() must return list[ValidationIssue]"

    res = await adapter.run_action(
        action="unknown_action_conformance",
        project_root=sample_project,
        params={},
        install=fake_install,
    )
    assert isinstance(res, ActionResult)
    assert res.ok is False, "C6: unknown/unverified action must never claim ok=True"
    return {
        "engine": adapter.engine,
        "detected_count": len(installs),
        "probe_missing_ok": probe_res.ok,
        "issues_count": len(issues),
        "conformance": "passed",
    }
