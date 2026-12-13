"""SQLModel persistence tables for UAGS (Ch. 8.3, Ch. 8.4, Ch. 40.2).

Layer: L5 infrastructure. Separated from L4 domain entities (Ch. 7.2.1).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class AppSettingRow(SQLModel, table=True):
    __tablename__ = "app_setting"
    key: str = Field(primary_key=True, max_length=120)
    value_json: str = Field(default="{}")
    updated_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class SchemaMetaRow(SQLModel, table=True):
    __tablename__ = "schema_meta"
    id: int = Field(primary_key=True)
    schema_version: int
    alembic_revision: str = Field(max_length=64)
    applied_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class ProjectRow(SQLModel, table=True):
    __tablename__ = "project"
    __table_args__ = (UniqueConstraint("root_path", name="uq_project_root"),)

    id: str = Field(primary_key=True, max_length=36)
    name: str = Field(max_length=120, index=True)
    root_path: str = Field(max_length=1024)
    engine: str = Field(max_length=32)
    engine_version: str | None = Field(default=None, max_length=64)
    template_id: str | None = Field(default=None, max_length=64)
    workspace_mode: str = Field(default="owned", max_length=16)
    state: str = Field(default="active", max_length=16, index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    last_opened_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    notes: str | None = Field(default=None, max_length=8000)


class ProjectSettingRow(SQLModel, table=True):
    __tablename__ = "project_setting"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_proj_setting"),)

    id: str = Field(primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="project.id", index=True, max_length=36)
    key: str = Field(max_length=120)
    value_json: str = Field(default="{}")


class EngineInstallationRow(SQLModel, table=True):
    __tablename__ = "engine_installation"
    id: str = Field(primary_key=True, max_length=36)
    engine: str = Field(max_length=32, index=True)
    version: str = Field(max_length=64)
    exe_path_abs: str = Field(max_length=1024)
    probe_status: str = Field(default="unknown", max_length=32)
    probe_detail: str | None = Field(default=None, max_length=1000)
    capabilities_json: str = Field(default="[]")
    unsupported_json: str = Field(default="{}")
    last_probed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class TemplateRow(SQLModel, table=True):
    __tablename__ = "template"
    id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=120)
    genres_json: str = Field(default="[]")
    engines_json: str = Field(default="[]")
    manifest_json: str = Field(default="{}")
    valid: bool = Field(default=True)


class WorkflowRow(SQLModel, table=True):
    __tablename__ = "workflow"
    id: str = Field(primary_key=True, max_length=64)
    project_id: str | None = Field(default=None, foreign_key="project.id", max_length=36)
    name: str = Field(max_length=120)
    draft_json: str = Field(default="{}")
    published_version: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class WorkflowVersionRow(SQLModel, table=True):
    __tablename__ = "workflow_version"
    __table_args__ = (UniqueConstraint("workflow_id", "version", name="uq_wf_ver"),)
    id: str = Field(primary_key=True, max_length=36)
    workflow_id: str = Field(foreign_key="workflow.id", index=True, max_length=64)
    version: int
    content_json: str
    content_sha256: str = Field(max_length=64)
    note: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class JobRow(SQLModel, table=True):
    __tablename__ = "job"
    __table_args__ = (
        Index("ix_job_sched", "state", "priority", "created_at"),
        Index("ix_job_proj_state", "project_id", "state"),
    )

    id: str = Field(primary_key=True, max_length=36)
    project_id: str | None = Field(default=None, foreign_key="project.id", max_length=36)
    type: str = Field(max_length=64, index=True)
    job_class: str = Field(default="light", max_length=16)
    state: str = Field(default="queued", max_length=32)
    priority: int = Field(default=5)
    idempotency_key: str | None = Field(default=None, max_length=128, index=True)
    params_json: str = Field(default="{}")
    result_json: str | None = Field(default=None)
    error_code: str | None = Field(default=None, max_length=32)
    error_message: str | None = Field(default=None, max_length=4000)
    attempt: int = Field(default=0)
    max_attempts: int = Field(default=1)
    timeout_seconds: int = Field(default=600)
    estimated_peak_mb: int = Field(default=128)
    cancel_requested: bool = Field(default=False)
    queue_reason: str | None = Field(default=None, max_length=500)
    created_by: str = Field(default="user", max_length=120)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    heartbeat_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class JobStepRow(SQLModel, table=True):
    __tablename__ = "job_step"
    __table_args__ = (UniqueConstraint("job_id", "seq", name="uq_step_seq"),)

    id: str = Field(primary_key=True, max_length=36)
    job_id: str = Field(foreign_key="job.id", index=True, max_length=36)
    seq: int
    name: str = Field(max_length=120)
    state: str = Field(default="pending", max_length=32)
    checkpoint_json: str | None = Field(default=None)
    output_json: str | None = Field(default=None)
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class JobLogRow(SQLModel, table=True):
    __tablename__ = "job_log"
    __table_args__ = (Index("ix_job_log_seq", "job_id", "seq"),)

    id: int | None = Field(default=None, primary_key=True)
    job_id: str = Field(foreign_key="job.id", max_length=36)
    seq: int
    ts: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    stream: str = Field(default="stdout", max_length=16)
    level: str = Field(default="info", max_length=16)
    line: str = Field(max_length=4000)


class AgentRoleRow(SQLModel, table=True):
    __tablename__ = "agent_role"
    id: str = Field(primary_key=True, max_length=64)
    title: str = Field(max_length=120)
    purpose: str = Field(max_length=1000)
    grants_json: str = Field(default="[]")
    prompt_version: int = Field(default=1)
    enabled: bool = Field(default=True)


class AgentRunRow(SQLModel, table=True):
    __tablename__ = "agent_run"
    id: str = Field(primary_key=True, max_length=36)
    project_id: str | None = Field(default=None, foreign_key="project.id", max_length=36)
    role_id: str = Field(max_length=64, index=True)
    status: str = Field(default="running", max_length=32, index=True)
    objective: str = Field(max_length=4000)
    provider_id: str | None = Field(default=None, max_length=64)
    model_id: str | None = Field(default=None, max_length=120)
    routing_json: str = Field(default="{}")
    context_snapshot_json: str = Field(default="{}")
    context_sha256: str | None = Field(default=None, max_length=64)
    result_json: str | None = Field(default=None)
    tokens_in: int = Field(default=0)
    tokens_out: int = Field(default=0)
    wall_clock_s: float = Field(default=0.0)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class AgentMessageRow(SQLModel, table=True):
    __tablename__ = "agent_message"
    id: str = Field(primary_key=True, max_length=36)
    run_id: str = Field(foreign_key="agent_run.id", index=True, max_length=36)
    seq: int
    role: str = Field(max_length=32)
    content: str
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class ToolCallRow(SQLModel, table=True):
    __tablename__ = "tool_call"
    id: str = Field(primary_key=True, max_length=36)
    job_id: str | None = Field(default=None, foreign_key="job.id", index=True, max_length=36)
    agent_run_id: str | None = Field(default=None, max_length=36, index=True)
    actor: str = Field(max_length=120)
    tool_name: str = Field(max_length=120, index=True)
    tier: str = Field(max_length=16)
    args_sha256: str = Field(max_length=64)
    outcome: str = Field(max_length=32)
    error_code: str | None = Field(default=None, max_length=32)
    duration_ms: float = Field(default=0.0)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class ToolSpecRow(SQLModel, table=True):
    __tablename__ = "tool_spec"
    name: str = Field(primary_key=True, max_length=120)
    version: str = Field(max_length=32)
    tier: str = Field(max_length=16)
    review_state: str = Field(max_length=16)
    spec_json: str


class ApprovalRow(SQLModel, table=True):
    __tablename__ = "approval"
    id: str = Field(primary_key=True, max_length=36)
    job_id: str | None = Field(default=None, foreign_key="job.id", max_length=36)
    agent_run_id: str | None = Field(default=None, max_length=36)
    project_id: str | None = Field(default=None, max_length=36)
    actor: str = Field(default="user", max_length=120)
    tool_name: str | None = Field(default=None, max_length=120)
    kind: str = Field(max_length=48)
    tier: str = Field(max_length=16)
    title: str = Field(max_length=200)
    detail_json: str = Field(default="{}")
    state: str = Field(default="pending", max_length=16, index=True)
    requested_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    resolved_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    resolved_by: str | None = Field(default=None, max_length=120)
    reason: str | None = Field(default=None, max_length=2000)


class GrantRow(SQLModel, table=True):
    __tablename__ = "grant"
    __table_args__ = (Index("ix_grant_actor_tool", "actor", "tool"),)

    id: str = Field(primary_key=True, max_length=36)
    actor: str = Field(max_length=120)
    tool: str = Field(max_length=120)
    scope_json: str = Field(default="{}")
    project_id: str | None = Field(default=None, max_length=36)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    granted_by: str = Field(max_length=120)
    reason: str | None = Field(default=None, max_length=1000)
    revoked: bool = Field(default=False)


class AuditEventRow(SQLModel, table=True):
    __tablename__ = "audit_event"
    __table_args__ = (Index("ix_audit_action_ts", "action", "ts"),)

    id: str = Field(primary_key=True, max_length=26)
    ts: datetime = Field(default_factory=utcnow, index=True, sa_type=DateTime(timezone=True))
    actor: str = Field(max_length=120)
    action: str = Field(max_length=64)
    subject: str | None = Field(default=None, max_length=200)
    detail_json: str = Field(default="{}")
    prev_hash: str = Field(max_length=64)
    hash: str = Field(max_length=64)


class EventRow(SQLModel, table=True):
    __tablename__ = "event"
    seq: int | None = Field(default=None, primary_key=True)
    event_type: str = Field(max_length=64, index=True)
    payload_json: str
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class AssetLicenceRow(SQLModel, table=True):
    __tablename__ = "asset_licence"
    id: str = Field(primary_key=True, max_length=36)
    licence_type: str = Field(max_length=64)
    commercial_use: str = Field(default="unknown", max_length=32)
    attribution_required: bool | None = Field(default=None)
    source: str | None = Field(default=None, max_length=500)
    evidence: str | None = Field(default=None, max_length=1000)
    reviewed_by: str | None = Field(default=None, max_length=120)
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class AssetRow(SQLModel, table=True):
    __tablename__ = "asset"
    __table_args__ = (Index("ix_asset_project_kind", "project_id", "kind"),)

    id: str = Field(primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="project.id", index=True, max_length=36)
    kind: str = Field(max_length=24)
    state: str = Field(default="draft", max_length=32)
    name: str = Field(max_length=160)
    rel_path: str = Field(max_length=1024)
    sha256: str = Field(max_length=64, index=True)
    bytes: int
    mime: str = Field(max_length=128)
    manifest_json: str = Field(default="{}")
    licence_id: str | None = Field(default=None, foreign_key="asset_licence.id", max_length=36)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class AssetVersionRow(SQLModel, table=True):
    __tablename__ = "asset_version"
    id: str = Field(primary_key=True, max_length=36)
    asset_id: str = Field(foreign_key="asset.id", index=True, max_length=36)
    version: int
    sha256: str = Field(max_length=64)
    rel_path: str = Field(max_length=1024)
    reason: str = Field(max_length=64)
    manifest_json: str = Field(default="{}")
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class AssetDependencyRow(SQLModel, table=True):
    __tablename__ = "asset_dependency"
    id: str = Field(primary_key=True, max_length=36)
    asset_id: str = Field(foreign_key="asset.id", index=True, max_length=36)
    depends_on_asset_id: str = Field(foreign_key="asset.id", index=True, max_length=36)


class ImportBatchRow(SQLModel, table=True):
    __tablename__ = "import_batch"
    id: str = Field(primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="project.id", index=True, max_length=36)
    state: str = Field(default="staged", max_length=32)
    staging_rel_path: str = Field(max_length=1024)
    plan_json: str = Field(default="{}")
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class TestRunRow(SQLModel, table=True):
    __tablename__ = "test_run"
    id: str = Field(primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="project.id", index=True, max_length=36)
    suite: str = Field(max_length=120)
    status: str = Field(max_length=32)
    exit_code: int = Field(default=0)
    duration_s: float = Field(default=0.0)
    evidence_rel_path: str = Field(max_length=1024)
    commit_sha: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class TestCaseResultRow(SQLModel, table=True):
    __tablename__ = "test_case_result"
    __table_args__ = (Index("ix_tcr_run_status", "test_run_id", "status"),)
    id: str = Field(primary_key=True, max_length=36)
    test_run_id: str = Field(foreign_key="test_run.id", max_length=36)
    name: str = Field(max_length=256)
    status: str = Field(max_length=32)
    duration_s: float = Field(default=0.0)
    evidence_path: str | None = Field(default=None, max_length=1024)


class BuildRow(SQLModel, table=True):
    __tablename__ = "build"
    id: str = Field(primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="project.id", index=True, max_length=36)
    job_id: str | None = Field(default=None, max_length=36)
    target: str = Field(max_length=64)
    status: str = Field(max_length=32)
    artifact_path: str | None = Field(default=None, max_length=1024)
    artifact_sha256: str | None = Field(default=None, max_length=64)
    provenance_json: str = Field(default="{}")
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class ProviderConfigRow(SQLModel, table=True):
    __tablename__ = "provider"
    id: str = Field(primary_key=True, max_length=64)
    kind: str = Field(max_length=32)
    display_name: str = Field(max_length=120)
    base_url: str = Field(max_length=512)
    secret_ref: str | None = Field(default=None, max_length=120)
    models: str = Field(default="[]")
    default_model: str | None = Field(default=None, max_length=120)
    enabled: bool = Field(default=True)
    cost_policy: str = Field(default="unknown", max_length=32)
    max_tokens_per_day: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class ProviderUsageRow(SQLModel, table=True):
    __tablename__ = "provider_usage"
    __table_args__ = (Index("ix_provider_usage_day", "provider_id", "day"),)
    id: str = Field(primary_key=True, max_length=36)
    provider_id: str = Field(foreign_key="provider.id", max_length=64)
    day: str = Field(max_length=10)
    requests: int = Field(default=0)
    tokens_in: int = Field(default=0)
    tokens_out: int = Field(default=0)
    cost_estimate_usd: float | None = Field(default=None)


class McpServerRow(SQLModel, table=True):
    __tablename__ = "mcp_server"
    id: str = Field(primary_key=True, max_length=64)
    name: str = Field(max_length=120)
    transport: str = Field(max_length=32)
    command: str | None = Field(default=None, max_length=1024)
    args: str = Field(default="[]")
    cwd: str | None = Field(default=None, max_length=1024)
    url: str | None = Field(default=None, max_length=512)
    protocol_version: str = Field(default="2026-07-28", max_length=32)
    enabled: bool = Field(default=False)
    trust: str = Field(default="untrusted", max_length=32)
    env_allowlist: str = Field(default="[]")
    timeout_s: int = Field(default=30)
    max_restarts: int = Field(default=3)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class McpToolPermissionRow(SQLModel, table=True):
    __tablename__ = "mcp_tool_permission"
    id: str = Field(primary_key=True, max_length=120)
    server_id: str = Field(foreign_key="mcp_server.id", max_length=64)
    tool_name: str = Field(max_length=120)
    tier: str = Field(default="restricted", max_length=16)
    schema_hash: str = Field(max_length=64)
    review_state: str = Field(default="in_review", max_length=16)
    reason: str | None = Field(default=None, max_length=500)


class PluginRow(SQLModel, table=True):
    __tablename__ = "plugin"
    id: str = Field(primary_key=True, max_length=120)
    name: str = Field(max_length=120)
    version: str = Field(max_length=32)
    enabled: bool = Field(default=False)
    manifest_hash: str = Field(max_length=64)
    manifest_json: str = Field(default="{}")
    install_path: str = Field(max_length=1024)
    installed_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class BackupRow(SQLModel, table=True):
    __tablename__ = "backup"
    id: str = Field(primary_key=True, max_length=36)
    path: str = Field(max_length=1024)
    bytes: int
    sha256: str = Field(max_length=64)
    integrity: str = Field(default="ok", max_length=32)
    schema_version: int = Field(default=1)
    kind: str = Field(default="manual", max_length=32)
    reason: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=utcnow, index=True, sa_type=DateTime(timezone=True))


class NotificationRow(SQLModel, table=True):
    __tablename__ = "notification"
    id: str = Field(primary_key=True, max_length=36)
    level: str = Field(default="info", max_length=16)
    title: str = Field(max_length=200)
    message: str = Field(max_length=2000)
    read: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
