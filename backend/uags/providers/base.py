"""Provider protocol, normalized request/response schemas, and loopback guard (Ch. 15)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    supports_tools: bool = False
    supports_json_mode: bool = False
    streaming: bool = False
    local_only: bool = True
    context_limit: int = 8192


@dataclass(slots=True)
class ProviderMessage:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str
    name: str | None = None


@dataclass(slots=True)
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderResponse:
    content: str
    model: str
    provider_id: str
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    finish_reason: str = "stop"
    raw: dict[str, Any] = field(default_factory=dict)


def is_loopback_url(url: str) -> bool:
    """Return True only if URL targets localhost/loopback (127.0.0.1, localhost, ::1)."""
    if not url or url.startswith("null://"):
        return True
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


class ModelProvider(Protocol):
    id: str
    kind: str
    capabilities: ProviderCapabilities

    async def health(self) -> dict[str, Any]: ...
    async def list_models(self) -> list[str]: ...
    async def generate(
        self,
        messages: list[ProviderMessage],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> ProviderResponse: ...
