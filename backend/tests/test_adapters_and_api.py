"""Adapter conformance, parser, asset licence gate, backup/restore, and end-to-end API tests."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from uags_adapter_api.conformance import run_conformance_checks
from uags_blender_adapter import BlenderAdapter
from uags_blender_adapter.version import profile_for_version
from uags_godot_adapter import GodotAdapter
from uags_unity_adapter import UnityAdapter
from uags_unity_adapter.logparse import parse_unity_log


async def test_all_adapters_pass_conformance_without_installed_engines(tmp_path: Path) -> None:
    sample_proj = tmp_path / "sample"
    sample_proj.mkdir()
    for adapter in (UnityAdapter(), BlenderAdapter(), GodotAdapter()):
        res = await run_conformance_checks(adapter, sample_proj)
        assert res["conformance"] == "passed"


def test_unity_log_parser_and_blender_version_profile() -> None:
    log_text = (
        "[UAGS_MARKER:BRIDGE_STARTED] action=build\n"
        "Assets/Scripts/Test.cs(12,4): error CS0103: The name 'Foo' does not exist\n"
        "Tests: 5, Passed: 4, Failed: 1\n"
    )
    parsed = parse_unity_log(log_text)
    assert parsed.has_failures()
    assert parsed.markers == ["BRIDGE_STARTED"]
    assert parsed.compiler_errors[0]["code"] == "CS0103"
    assert parsed.tests_failed == 1

    prof36 = profile_for_version("Blender 3.6.5")
    prof42 = profile_for_version("Blender 4.2.1")
    assert prof36.eevee_engine == "BLENDER_EEVEE"
    assert prof42.eevee_engine == "BLENDER_EEVEE_NEXT"
    assert prof42.principled_specular_socket == "Specular IOR Level"


def test_end_to_end_project_template_assets_backup_and_redacted_diag(app_client) -> None:
    _app, client, hdr = app_client

    # 1. Store secret and verify it never leaks into diagnostics zip
    secret_val = "sk-top-secret-abcdef1234567890abcdef"
    assert client.post("/api/v1/secrets", headers=hdr, json={"name": "test_api_key", "value": secret_val}).status_code == 201

    # 2. Templates & Project creation from MVP template
    tpls = client.get("/api/v1/templates", headers=hdr).json()["data"]
    assert {t["id"] for t in tpls} >= {"open-world-survival", "horror-walking-sim", "puzzle-grid"}

    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"name": "Sky Survival", "engine": "unity", "template_id": "open-world-survival"},
    ).json()["data"]
    pid = proj["id"]
    assert Path(proj["root_path"], "Docs/GDD.md").is_file()

    # 3. Stage & commit an asset, then enforce licence gate
    staged = client.post(
        f"/api/v1/projects/{pid}/imports/stage",
        headers=hdr,
        json={"files": [{"rel_path": "Assets/Textures/bark.txt", "content_text": "stub texture"}]},
    ).json()["data"]
    assert client.post(f"/api/v1/imports/{staged['id']}/commit", headers=hdr).status_code == 200

    asset_unknown = client.post(
        f"/api/v1/projects/{pid}/assets",
        headers=hdr,
        json={
            "kind": "texture",
            "name": "Bark",
            "rel_path": "Assets/Textures/bark.txt",
            "licence": {"licence_type": "unknown", "commercial_use": "unknown"},
        },
    ).json()["data"]
    assert client.post(f"/api/v1/assets/{asset_unknown['id']}/transition", headers=hdr, json={"state": "validated"}).status_code == 200
    r_block = client.post(f"/api/v1/assets/{asset_unknown['id']}/transition", headers=hdr, json={"state": "staged"})
    assert r_block.status_code == 409
    assert r_block.json()["error"]["code"] == "UAGS-AST-002"

    # 4. Offline catalogue search
    cat = client.get("/api/v1/catalogue?q=godot", headers=hdr).json()["data"]["entries"]
    assert len(cat) >= 1

    # 5. Backup + Verify + Restore (with typed RESTORE confirmation)
    bak = client.post("/api/v1/backups", headers=hdr, json={"kind": "manual"}).json()["data"]
    assert client.post(f"/api/v1/backups/{bak['id']}/verify", headers=hdr).json()["data"]["ok"] is True
    assert client.post(f"/api/v1/backups/{bak['id']}/restore", headers=hdr, json={"confirm_text": "NOPE"}).status_code == 403
    rst = client.post(f"/api/v1/backups/{bak['id']}/restore", headers=hdr, json={"confirm_text": "RESTORE"})
    assert rst.status_code == 200
    assert rst.json()["data"]["integrity"] == "ok"

    # 6. Diagnostics bundle redacts secrets
    diag = client.post("/api/v1/diagnostics/bundle", headers=hdr).json()["data"]
    with zipfile.ZipFile(diag["bundle_path"], "r") as zf:
        for name in zf.namelist():
            content = zf.read(name).decode("utf-8", errors="replace")
            assert secret_val not in content


@pytest.mark.requires_unity
def test_live_unity_batchmode_smoke() -> None:
    pytest.skip("Unity 6 is not installed in this environment")


@pytest.mark.requires_blender
def test_live_blender_headless_smoke() -> None:
    pytest.skip("Blender 3.6/4.x is not installed in this environment")


def test_sidecar_subprocess_stdin_handshake_and_loopback(tmp_path: Path) -> None:
    import json
    import subprocess
    import sys

    import httpx

    token = "subproc-stdin-secret-token-1234567890"
    data_dir = tmp_path / "sidecar_data"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uags",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--data-dir",
            str(data_dir),
            "--token-stdin",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(f"{token}\n")
        proc.stdin.flush()
        proc.stdin.close()

        ready_raw = proc.stdout.readline().strip()
        ready = json.loads(ready_raw)
        assert ready["uags_ready"] is True
        assert ready["host"] == "127.0.0.1"
        port = int(ready["port"])
        assert port > 0

        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/health", timeout=5.0).status_code == 200
        assert httpx.get(f"{base}/api/v1/health/handshake", timeout=5.0).status_code == 401
        ok_resp = httpx.get(
            f"{base}/api/v1/health/handshake",
            headers={"Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["data"]["authenticated"] is True
    finally:
        proc.terminate()
        proc.wait(timeout=5)
