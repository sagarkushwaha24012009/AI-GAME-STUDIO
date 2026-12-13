"""Configuration management using pydantic-settings, TOML/JSON files, and UAGS_* env vars.

Layer: infrastructure/bootstrap (Ch. 40.3, Ch. 39.1).
"""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def default_data_dir() -> Path:
    """Resolve per-user local app data directory without admin rights."""
    override = os.environ.get("UAGS_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return (Path(local_app) / "UniversalAIGameStudio").resolve()
    return (Path.home() / ".local" / "share" / "UniversalAIGameStudio").resolve()


def repo_root_dir() -> Path:
    """Locate the repository root containing templates/, presets/, and config/."""
    # backend/uags/config.py -> parents[2] is repo root when running from source
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "config").is_dir() or (candidate / "templates").is_dir():
        return candidate
    return Path.cwd().resolve()


class AppSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = "en"
    low_spec_mode: bool = False
    telemetry: bool = False


class ApiSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    port: int = 0
    request_timeout_s: int = 30
    max_json_body_mb: int = 8
    max_upload_mb: int = 512


class WorkspaceSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roots: list[str] = Field(default_factory=list)


class LimitsSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    heavy_slots: int = 1
    light_slots: int = 4
    provider_slots: int = 2
    per_project_running: int = 3
    max_queue_depth: int = 200
    memory_floor_mb: int = 2048
    disk_floor_gb: int = 5


class JobsSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_timeout_s: int = 600
    cancel_grace_s: int = 5
    checkpoint_max_bytes: int = 65536
    log_retention_days: int = 30
    job_retention_days: int = 90


class ProvidersSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    network_enabled: bool = False
    default_route: str = "local_first"
    daily_cost_cap_usd: float = 0.0


class PermissionsSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_safe: str = "allow"
    default_impactive: str = "ask"
    default_restricted: str = "block"
    session_grants_enabled: bool = True
    session_grant_max_hours: int = 8


class EnginesSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unity_scan_paths: list[str] = Field(
        default_factory=lambda: [r"C:\Program Files\Unity\Hub\Editor"]
    )
    blender_scan_paths: list[str] = Field(
        default_factory=lambda: [r"C:\Program Files\Blender Foundation"]
    )
    allow_beta_editors: bool = False


class UiSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scale: float = 1.0
    animations: bool = True
    log_buffer_lines: int = 20000
    poll_interval_ms: int = 1000


class BackupSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto: bool = True
    interval_hours: int = 6
    retention_daily: int = 14
    retention_weekly: int = 8
    retention_monthly: int = 6
    max_total_gb: int = 2


class Settings(BaseSettings):
    """Top-level UAGS runtime configuration (Ch. 40.3, Appendix B.8)."""

    model_config = SettingsConfigDict(
        env_prefix="UAGS_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    app: AppSection = Field(default_factory=AppSection)
    api: ApiSection = Field(default_factory=ApiSection)
    workspace: WorkspaceSection = Field(default_factory=WorkspaceSection)
    limits: LimitsSection = Field(default_factory=LimitsSection)
    jobs: JobsSection = Field(default_factory=JobsSection)
    providers: ProvidersSection = Field(default_factory=ProvidersSection)
    permissions: PermissionsSection = Field(default_factory=PermissionsSection)
    engines: EnginesSection = Field(default_factory=EnginesSection)
    ui: UiSection = Field(default_factory=UiSection)
    backup: BackupSection = Field(default_factory=BackupSection)

    data_dir: Path = Field(default_factory=default_data_dir)
    repo_root: Path = Field(default_factory=repo_root_dir)
    log_level: str = "info"
    disable_network: bool = False
    test_mode: bool = False
    debug_openapi: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "db" / "uags.sqlite3"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "db" / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def secrets_dir(self) -> Path:
        return self.data_dir / "secrets"

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def bundles_dir(self) -> Path:
        return self.data_dir / "bundles"

    @property
    def network_allowed(self) -> bool:
        return self.providers.network_enabled and not self.disable_network

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.db_path.parent,
            self.backups_dir,
            self.logs_dir,
            self.secrets_dir,
            self.jobs_dir,
            self.cache_dir,
            self.bundles_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def load_config(config_path: Path | None = None) -> tuple[Settings, list[str]]:
    """Load config from TOML/JSON + env vars. Rejects unknown keys with warnings."""
    warnings: list[str] = []
    data_dir = default_data_dir()
    raw: dict[str, Any] = {}

    env_cfg = os.environ.get("UAGS_CONFIG")
    toml_candidate = config_path or (Path(env_cfg) if env_cfg else data_dir / "config.toml")
    if toml_candidate.is_file():
        try:
            with toml_candidate.open("rb") as f:
                raw = _deep_merge(raw, tomllib.load(f))
        except Exception as exc:
            warnings.append(f"Invalid config TOML {toml_candidate}: {exc}")

    json_candidate = data_dir / "settings.json"
    if json_candidate.is_file():
        try:
            parsed = json.loads(json_candidate.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                raw = _deep_merge(raw, parsed)
        except Exception as exc:
            warnings.append(f"Invalid settings JSON {json_candidate}: {exc}")

    # Apply simple environment overrides
    env_overrides: dict[str, Any] = {}
    if "UAGS_LOG_LEVEL" in os.environ:
        env_overrides["log_level"] = os.environ["UAGS_LOG_LEVEL"].lower()
    if os.environ.get("UAGS_DISABLE_NETWORK", "").lower() in ("1", "true", "yes"):
        env_overrides["disable_network"] = True
    if os.environ.get("UAGS_TEST_MODE", "").lower() in ("1", "true", "yes"):
        env_overrides["test_mode"] = True

    merged = _deep_merge(raw, env_overrides)
    try:
        settings = Settings(**merged)
    except Exception as exc:
        warnings.append(f"Settings schema validation failed, falling back to defaults: {exc}")
        settings = Settings(**env_overrides)

    # Default workspace root if none configured
    if not settings.workspace.roots:
        default_projects = (data_dir / "Projects").resolve()
        default_projects.mkdir(parents=True, exist_ok=True)
        settings.workspace.roots = [str(default_projects)]

    settings.ensure_directories()
    return settings, warnings
