"""Strict Pydantic request schemas for UAGS HTTP API v1 (Ch. 9)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    engine: str = Field(default="agnostic")
    engine_version: str | None = Field(default=None, max_length=64)
    root_path: str | None = Field(default=None, max_length=1024)
    template_id: str | None = Field(default=None, max_length=64)
    workspace_mode: str = Field(default="owned")
    notes: str | None = Field(default=None, max_length=8000)


class UpdateProjectRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=8000)
    state: str | None = None
    engine_version: str | None = Field(default=None, max_length=64)


class DeleteProjectRequest(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=120)
    delete_files: bool = False


class SubmitJobRequest(BaseModel):
    type: str = Field(min_length=1, max_length=64)
    project_id: str | None = None
    job_class: str = Field(default="light")
    priority: int = Field(default=5, ge=1, le=10)
    estimated_peak_mb: int = Field(default=128, ge=32, le=16384)
    timeout_seconds: int = Field(default=600, ge=1, le=86400)
    idempotency_key: str | None = Field(default=None, max_length=128)
    params: dict[str, Any] = Field(default_factory=dict)


class ResolveApprovalRequest(BaseModel):
    decision: str  # "approved" | "denied"
    reason: str | None = Field(default=None, max_length=2000)
    grant_minutes: int | None = Field(default=30, ge=0, le=1440)


class CreateGrantRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=120)
    tool: str = Field(min_length=1, max_length=120)
    duration_minutes: int = Field(default=30, ge=1, le=1440)
    project_id: str | None = None
    scope: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = Field(default=None, max_length=1000)


class CreateWorkflowRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    project_id: str | None = None
    draft: dict[str, Any]


class UpdateWorkflowRequest(BaseModel):
    name: str | None = None
    draft: dict[str, Any]


class ValidateWorkflowRequest(BaseModel):
    draft: dict[str, Any]


class PublishWorkflowRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class RunWorkflowRequest(BaseModel):
    project_id: str | None = None
    version: int | None = None
    approval_id: str | None = None


class ExecuteToolRequest(BaseModel):
    project_id: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = None


class RegisterEngineRequest(BaseModel):
    engine: str
    exe_path: str = Field(min_length=1, max_length=1024)


class EngineActionRequest(BaseModel):
    engine: str
    action: str
    installation_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class RegisterAssetRequest(BaseModel):
    kind: str
    name: str = Field(min_length=1, max_length=160)
    rel_path: str = Field(min_length=1, max_length=1024)
    manifest: dict[str, Any] = Field(default_factory=dict)
    licence: dict[str, Any] | None = None


class TransitionAssetRequest(BaseModel):
    state: str


class StageImportFile(BaseModel):
    rel_path: str = Field(min_length=1, max_length=1024)
    content_text: str


class StageImportRequest(BaseModel):
    files: list[StageImportFile] = Field(min_length=1, max_length=50)


class RunAgentRequest(BaseModel):
    role_id: str
    objective: str = Field(min_length=1, max_length=4000)
    project_id: str | None = None
    provider_id: str | None = None
    model: str | None = None


class UpsertProviderRequest(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    kind: str
    display_name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=1, max_length=512)
    secret_ref: str | None = None
    models: list[str] = Field(default_factory=list)
    default_model: str | None = None
    enabled: bool = True
    cost_policy: str = "unknown"
    max_tokens_per_day: int = Field(default=0, ge=0)


class PutSecretRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=8192)


class GitCommitRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    paths: list[str] | None = None
    approval_id: str | None = None


class CreateBackupRequest(BaseModel):
    kind: str = "manual"
    reason: str | None = None


class RestoreBackupRequest(BaseModel):
    confirm_text: str = Field(min_length=1, max_length=32)


class UpdateSettingsRequest(BaseModel):
    network_enabled: bool | None = None
    default_provider: str | None = None
    theme: str | None = None
