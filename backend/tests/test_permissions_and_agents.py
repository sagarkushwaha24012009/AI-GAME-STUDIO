"""Security, permission gateway, agent least-privilege, and claim verification tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from uags.app import build_container
from uags.config import Settings
from uags.domain.permission import Actor
from uags.providers.base import ProviderResponse
from uags.providers.mock_provider import MockProvider


@pytest.mark.security
def test_api_rejects_missing_or_wrong_bearer_token(app_client) -> None:
    _app, client, auth_headers = app_client
    # Liveness /health is intentionally open
    assert client.get("/health").status_code == 200
    # /api/v1/* requires exact Bearer token
    r_no_auth = client.get("/api/v1/system/status")
    assert r_no_auth.status_code == 401
    assert r_no_auth.json()["error"]["code"] == "UAGS-AUTH-001"

    r_bad_auth = client.get("/api/v1/system/status", headers={"Authorization": "Bearer wrong"})
    assert r_bad_auth.status_code == 401

    r_ok = client.get("/api/v1/system/status", headers=auth_headers)
    assert r_ok.status_code == 200


@pytest.mark.security
def test_restricted_never_granted_to_agents_and_impactive_requires_approval(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        agent = Actor(id="gameplay_systems", kind="agent")
        dec_restricted = c.permissions.authorize(
            actor=agent,
            tool_name="system.wipe",
            tier="restricted",
        )
        assert dec_restricted.kind == "deny"

        dec_impactive = c.permissions.authorize(
            actor=agent,
            tool_name="fs.write",
            tier="impactive",
            args={"rel_path": "Assets/Scripts/Test.cs"},
        )
        assert dec_impactive.kind == "require_approval"
        approval_id = dec_impactive.scope.get("approval_id")
        assert approval_id is not None

        # Resolving approval creates temporary Grant so next check passes
        c.approvals.resolve_approval(
            approval_id,
            decision="approved",
            grant_minutes=15,
        )
        dec_after = c.permissions.authorize(
            actor=agent,
            tool_name="fs.write",
            tier="impactive",
            args={"rel_path": "Assets/Scripts/Test.cs"},
        )
        assert dec_after.kind == "allow"
    finally:
        c.db.close()


async def test_agent_runtime_flags_hallucinated_claims(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        proj = c.projects.create_project(name="Claim Check", template_id="puzzle-grid")
        fake_resp = ProviderResponse(
            content='{"summary": "Checked files", "claims": [{"kind": "file_exists", "target": "DoesNotExist.cs", "detail": "Claimed"}]}',
            model="mock-v1",
            provider_id="mock",
            tokens_in=10,
            tokens_out=12,
        )
        c.providers.register_runtime_override("mock", MockProvider(responses=[fake_resp]))
        run = await c.agents.run(
            role_id="producer",
            objective="Inspect grid project",
            project_id=proj["id"],
            provider_id="mock",
        )
        assert run["status"] == "succeeded"
        assert len(run["result"]["unverified_claims"]) == 1
        assert run["result"]["unverified_claims"][0]["target"] == "DoesNotExist.cs"
    finally:
        c.db.close()


@pytest.mark.security
def test_remote_provider_blocked_when_network_disabled(temp_settings: Settings) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    c = build_container(settings=temp_settings, repo_root=repo_root)
    try:
        from uags.errors import AppError, ErrorCode

        with pytest.raises(AppError) as exc_info:
            c.providers.upsert_provider(
                provider_id="remote_oai",
                kind="openai_compatible",
                display_name="Remote OpenAI",
                base_url="https://api.openai.com/v1",
            )
        assert exc_info.value.code == ErrorCode.NET_001
    finally:
        c.db.close()
