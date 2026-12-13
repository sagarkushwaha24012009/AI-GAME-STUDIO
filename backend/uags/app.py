"""Application dependency container and FastAPI factory (Ch. 6, Ch. 9, Ch. 11)."""

from __future__ import annotations

import asyncio
import hmac
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from uags import __version__
from uags.adapters.registry import AdapterRegistry
from uags.api.v1.router import api_router
from uags.clock import default_clock
from uags.config import Settings, load_config
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.memory import ResourceGovernor
from uags.infra.secrets import SecretStore
from uags.logging import configure_logging
from uags.providers.registry import ProviderRegistry
from uags.services.agents.context import ContextBuilder
from uags.services.agents.roles import RoleRegistry
from uags.services.agents.runtime import AgentRuntime
from uags.services.assets.service import AssetService
from uags.services.backup.service import BackupService
from uags.services.catalogue.service import CatalogueService
from uags.services.git.service import GitService
from uags.services.jobs.recovery import recover_interrupted_jobs
from uags.services.jobs.runner import JobContext
from uags.services.jobs.service import JobService
from uags.services.obs.events import EventBus
from uags.services.permissions.approvals import ApprovalService
from uags.services.permissions.audit import AuditService
from uags.services.permissions.gateway import PermissionGateway
from uags.services.projects.service import ProjectService
from uags.services.projects.templates import TemplateService
from uags.services.qa.service import QaAndBuildService
from uags.services.tools.builtin.catalog import register_all_builtin_tools
from uags.services.tools.executor import ToolExecutor
from uags.services.tools.registry import ToolRegistry
from uags.services.workflows.executor import WorkflowExecutor
from uags.services.workflows.service import WorkflowService


def _repo_root() -> Path:
    # backend/uags/app.py -> repo root
    return Path(__file__).resolve().parents[2]


@dataclass
class AppContainer:
    settings: Settings
    bearer_token: str
    db: Database
    governor: ResourceGovernor
    secrets: SecretStore
    events: EventBus
    audit: AuditService
    approvals: ApprovalService
    permissions: PermissionGateway
    templates: TemplateService
    projects: ProjectService
    assets: AssetService
    backups: BackupService
    catalogue: CatalogueService
    git: GitService
    tool_registry: ToolRegistry
    tool_executor: ToolExecutor
    providers: ProviderRegistry
    roles: RoleRegistry
    context_builder: ContextBuilder
    agents: AgentRuntime
    workflows: WorkflowService
    workflow_executor: WorkflowExecutor
    adapters: AdapterRegistry
    qa: QaAndBuildService
    jobs: JobService
    config_warnings: list[str]


def build_container(
    settings: Settings | None = None,
    bearer_token: str | None = None,
    repo_root: Path | None = None,
    config_warnings: list[str] | None = None,
) -> AppContainer:
    if settings is None:
        settings, loaded_warnings = load_config()
    else:
        loaded_warnings = []
    warnings = list(config_warnings or loaded_warnings)

    root = repo_root or _repo_root()
    configure_logging(settings.logs_dir, settings.log_level)

    db = Database(settings.db_path, supported_schema_version=1)
    db.create_all_tables()
    db.assert_schema_supported()

    governor = ResourceGovernor(
        settings.data_dir,
        memory_floor_mb=settings.limits.memory_floor_mb,
        disk_floor_gb=settings.limits.disk_floor_gb,
    )
    secrets_store = SecretStore(settings.secrets_dir)
    events = EventBus(db)
    audit = AuditService(db)
    approvals = ApprovalService(
        db,
        audit,
        events=events,
        default_expiry_minutes=30,
    )
    permissions = PermissionGateway(
        db,
        audit,
        approvals,
        preset_path=root / "presets" / "permissions.default.yaml",
    )
    templates = TemplateService(root / "templates", db)
    templates.scan_and_sync()
    projects = ProjectService(settings, db, templates, audit, events=events)
    assets = AssetService(db, projects, audit, events=events)
    backups = BackupService(settings, db, audit, events=events)
    catalogue = CatalogueService(root / "catalogue" / "repos.json")
    git = GitService(projects, permissions, audit)

    tool_registry = ToolRegistry(db)
    register_all_builtin_tools(tool_registry, projects=projects, governor=governor, git=git)
    tool_registry.sync_to_db()
    tool_executor = ToolExecutor(tool_registry, permissions, audit, db)

    providers = ProviderRegistry(settings, db, secrets_store)
    providers.seed_defaults()
    roles = RoleRegistry(root / "presets" / "agent_roles.yaml", db)
    context_builder = ContextBuilder(settings.db_path, projects)
    agents = AgentRuntime(
        db=db,
        roles=roles,
        providers=providers,
        context_builder=context_builder,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        projects=projects,
        audit=audit,
        events=events,
    )

    workflows = WorkflowService(
        db,
        audit,
        tool_registry,
        known_roles=roles.ids(),
    )

    async def _agent_step_runner(
        *,
        role_id: str,
        objective: str,
        project_id: str | None = None,
        context_extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await agents.run(
            role_id=role_id,
            objective=objective,
            project_id=project_id,
            context_extra=context_extra,
        )

    workflow_executor = WorkflowExecutor(
        workflows,
        tool_registry,
        tool_executor,
        agent_runner=_agent_step_runner,
    )

    adapters = AdapterRegistry(settings, db, projects, audit)
    qa = QaAndBuildService(db, projects, audit)
    jobs = JobService(
        db,
        governor,
        audit,
        events=events,
        light_slots=settings.limits.light_slots,
        heavy_slots=settings.limits.heavy_slots,
    )
    jobs.register_handler("workflow.run", workflow_executor.run_job)
    jobs.register_handler("engine.run", adapters.run_engine_job)

    async def _backup_job(ctx: JobContext) -> dict[str, Any]:
        return backups.create_backup(
            kind=str(ctx.params.get("kind", "manual")),
            reason=ctx.params.get("reason"),
            actor="job",
        )

    jobs.register_handler("backup.create", _backup_job)

    token = bearer_token or secrets.token_urlsafe(32)
    return AppContainer(
        settings=settings,
        bearer_token=token,
        db=db,
        governor=governor,
        secrets=secrets_store,
        events=events,
        audit=audit,
        approvals=approvals,
        permissions=permissions,
        templates=templates,
        projects=projects,
        assets=assets,
        backups=backups,
        catalogue=catalogue,
        git=git,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        providers=providers,
        roles=roles,
        context_builder=context_builder,
        agents=agents,
        workflows=workflows,
        workflow_executor=workflow_executor,
        adapters=adapters,
        qa=qa,
        jobs=jobs,
        config_warnings=warnings,
    )


def create_app(
    *,
    settings: Settings | None = None,
    bearer_token: str | None = None,
    start_jobs: bool = True,
    repo_root: Path | None = None,
) -> FastAPI:
    container = build_container(settings=settings, bearer_token=bearer_token, repo_root=repo_root)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        recover_interrupted_jobs(container.db, container.audit, events=container.events)
        container.events.bind_loop(asyncio.get_running_loop())
        if start_jobs:
            await container.jobs.start()
        container.audit.append("system", "backend.started", detail={"version": __version__})
        try:
            yield
        finally:
            if start_jobs:
                await container.jobs.stop()
            container.db.close()

    app = FastAPI(
        title="Universal AI Game Studio API",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1",
            "http://localhost",
            "tauri://localhost",
            "http://tauri.localhost",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def auth_and_request_guard(request: Request, call_next):
        req_id = request.headers.get("X-Request-Id") or new_uuid()
        request.state.request_id = req_id

        # Reject oversized JSON payloads (> 16 MB) before buffering full body
        cl = request.headers.get("content-length")
        if cl and int(cl) > 16 * 1024 * 1024:
            err = AppError(ErrorCode.GEN_003, "Request payload exceeds 16 MB limit")
            return JSONResponse(status_code=413, content=err.to_envelope(req_id))

        path = request.url.path
        if path != "/health" and not path.startswith("/docs") and not path.startswith("/openapi"):
            auth_header = request.headers.get("Authorization") or ""
            expected = f"Bearer {container.bearer_token}"
            if not hmac.compare_digest(auth_header, expected):
                err = AppError(ErrorCode.AUTH_001, "Missing or invalid Bearer authentication token")
                return JSONResponse(
                    status_code=401,
                    content=err.to_envelope(req_id),
                    headers={"X-Request-Id": req_id},
                )

        response = await call_next(request)
        response.headers["X-Request-Id"] = req_id
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        req_id = getattr(request.state, "request_id", "unknown")
        return JSONResponse(status_code=exc.http_status, content=exc.to_envelope(req_id))

    @app.get("/health")
    async def liveness_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "pid": os.getpid(),
            "ts": default_clock.now().isoformat(),
        }

    app.include_router(api_router, prefix="/api/v1")
    return app
