"""Shared pytest fixtures for UAGS backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from uags.app import create_app
from uags.config import LimitsSection, ProvidersSection, Settings, WorkspaceSection

TEST_TOKEN = "test-bearer-token-0123456789abcdef0123456789abcdef"


@pytest.fixture()
def temp_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    proj_root = tmp_path / "workspace"
    data_dir.mkdir(parents=True, exist_ok=True)
    proj_root.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        workspace=WorkspaceSection(roots=[str(proj_root)]),
        limits=LimitsSection(light_slots=4, heavy_slots=1, memory_floor_mb=64, disk_floor_gb=0),
        providers=ProvidersSection(network_enabled=False),
    )


@pytest.fixture()
def app_client(temp_settings: Settings):
    repo_root = Path(__file__).resolve().parents[2]
    app = create_app(
        settings=temp_settings,
        bearer_token=TEST_TOKEN,
        start_jobs=False,
        repo_root=repo_root,
    )
    with TestClient(app) as client:
        yield app, client, {"Authorization": f"Bearer {TEST_TOKEN}"}
