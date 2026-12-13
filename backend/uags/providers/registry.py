"""Provider registry, secret lookup, daily token cap enforcement, and usage ledger (Ch. 15)."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import select

from uags.clock import Clock, default_clock
from uags.config import Settings
from uags.errors import AppError, ErrorCode
from uags.ids import new_uuid
from uags.infra.db import Database
from uags.infra.models import ProviderConfigRow, ProviderUsageRow
from uags.infra.secrets import SecretStore
from uags.providers.base import ModelProvider, is_loopback_url
from uags.providers.llama_cpp_server import LlamaCppServerProvider
from uags.providers.null_provider import NullProvider
from uags.providers.ollama import OllamaProvider
from uags.providers.openai_compatible import OpenAICompatibleProvider


class ProviderRegistry:
    """Manages configured AI model providers and enforces offline/budget policies."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        secrets: SecretStore,
        clock: Clock | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.secrets = secrets
        self.clock = clock or default_clock
        self._overrides: dict[str, ModelProvider] = {}

    def register_runtime_override(self, provider_id: str, provider: ModelProvider) -> None:
        """Register an in-memory provider override (used cleanly in tests)."""
        self._overrides[provider_id] = provider

    def seed_defaults(self) -> None:
        defaults = [
            ProviderConfigRow(
                id="null",
                kind="null",
                display_name="Deterministic Offline Fallback (NullProvider)",
                base_url="null://local",
                models=json.dumps(["deterministic-null-v1"]),
                default_model="deterministic-null-v1",
                enabled=True,
                cost_policy="free_local",
                max_tokens_per_day=0,
                created_at=self.clock.now(),
            ),
            ProviderConfigRow(
                id="ollama_local",
                kind="ollama",
                display_name="Local Ollama (127.0.0.1:11434)",
                base_url="http://127.0.0.1:11434",
                models=json.dumps(["qwen2.5-coder:7b", "llama3.2:3b"]),
                default_model="qwen2.5-coder:7b",
                enabled=True,
                cost_policy="free_local",
                max_tokens_per_day=0,
                created_at=self.clock.now(),
            ),
        ]
        with self.db.write_session() as session:
            for item in defaults:
                if session.get(ProviderConfigRow, item.id) is None:
                    session.add(item)
            session.commit()

    def list_providers(self) -> list[dict[str, Any]]:
        self.seed_defaults()
        with self.db.read_session() as session:
            rows = session.exec(select(ProviderConfigRow)).all()
        return [self._serialize(r) for r in rows]

    def upsert_provider(
        self,
        *,
        provider_id: str,
        kind: str,
        display_name: str,
        base_url: str,
        secret_ref: str | None = None,
        models: list[str] | None = None,
        default_model: str | None = None,
        enabled: bool = True,
        cost_policy: str = "unknown",
        max_tokens_per_day: int = 0,
    ) -> dict[str, Any]:
        if kind not in {"null", "ollama", "llama_cpp_server", "openai_compatible"}:
            raise AppError(ErrorCode.GEN_003, f"Unsupported provider kind {kind!r}")
        if not is_loopback_url(base_url) and not self.settings.network_allowed:
            raise AppError(
                ErrorCode.NET_001,
                "Cannot configure remote provider while network_enabled=False",
            )
        with self.db.write_session() as session:
            row = session.get(ProviderConfigRow, provider_id)
            if row is None:
                row = ProviderConfigRow(
                    id=provider_id,
                    kind=kind,
                    display_name=display_name,
                    base_url=base_url,
                    created_at=self.clock.now(),
                )
            row.kind = kind
            row.display_name = display_name
            row.base_url = base_url
            row.secret_ref = secret_ref
            row.models = json.dumps(models or [])
            row.default_model = default_model
            row.enabled = enabled
            row.cost_policy = cost_policy
            row.max_tokens_per_day = max_tokens_per_day
            session.add(row)
            session.commit()
            session.refresh(row)
        return self._serialize(row)

    def resolve_provider(self, provider_id: str | None = None) -> ModelProvider:
        self.seed_defaults()
        pid = provider_id or "null"
        if pid in self._overrides:
            return self._overrides[pid]

        with self.db.read_session() as session:
            row = session.get(ProviderConfigRow, pid)
        if row is None:
            raise AppError(ErrorCode.PROV_001, f"Provider {pid!r} not found")
        if not row.enabled:
            raise AppError(ErrorCode.PROV_001, f"Provider {pid!r} is disabled")

        # Enforce daily token cap if configured
        if row.max_tokens_per_day > 0:
            used = self.get_today_tokens(pid)
            if used >= row.max_tokens_per_day:
                raise AppError(
                    ErrorCode.PROV_003,
                    f"Provider {pid!r} exceeded daily token limit ({used}/{row.max_tokens_per_day})",
                )

        if row.kind == "null":
            return NullProvider()
        if row.kind == "ollama":
            return OllamaProvider(
                provider_id=row.id,
                base_url=row.base_url,
                allow_remote=self.settings.network_allowed,
            )
        if row.kind == "llama_cpp_server":
            return LlamaCppServerProvider(provider_id=row.id, base_url=row.base_url)

        api_key = self.secrets.get_secret(row.secret_ref) if row.secret_ref else None
        return OpenAICompatibleProvider(
            provider_id=row.id,
            kind=row.kind,
            base_url=row.base_url,
            api_key=api_key,
            network_allowed=self.settings.network_allowed,
            default_model=row.default_model or "gpt-4o-mini",
        )

    def get_today_tokens(self, provider_id: str) -> int:
        day = self.clock.now().strftime("%Y-%m-%d")
        with self.db.read_session() as session:
            row = session.exec(
                select(ProviderUsageRow).where(
                    ProviderUsageRow.provider_id == provider_id,
                    ProviderUsageRow.day == day,
                )
            ).first()
            return (row.tokens_in + row.tokens_out) if row else 0

    def record_usage(self, provider_id: str, tokens_in: int, tokens_out: int) -> None:
        self.seed_defaults()
        with self.db.read_session() as session:
            if session.get(ProviderConfigRow, provider_id) is None:
                return
        day = self.clock.now().strftime("%Y-%m-%d")
        with self.db.write_session() as session:
            row = session.exec(
                select(ProviderUsageRow).where(
                    ProviderUsageRow.provider_id == provider_id,
                    ProviderUsageRow.day == day,
                )
            ).first()
            if row is None:
                row = ProviderUsageRow(
                    id=new_uuid(),
                    provider_id=provider_id,
                    day=day,
                )
            row.requests += 1
            row.tokens_in += max(0, tokens_in)
            row.tokens_out += max(0, tokens_out)
            session.add(row)
            session.commit()

    def _serialize(self, row: ProviderConfigRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "kind": row.kind,
            "display_name": row.display_name,
            "base_url": row.base_url,
            "secret_ref": row.secret_ref,
            "models": json.loads(row.models or "[]"),
            "default_model": row.default_model,
            "enabled": row.enabled,
            "cost_policy": row.cost_policy,
            "max_tokens_per_day": row.max_tokens_per_day,
            "today_tokens": self.get_today_tokens(row.id),
        }
