"""Deterministic MockProvider for automated unit and integration testing."""

from __future__ import annotations

from typing import Any

from uags.providers.base import (
    ProviderCapabilities,
    ProviderMessage,
    ProviderResponse,
    ToolCallRequest,
)


class MockProvider:
    """Scripted provider yielding predetermined responses in tests."""

    def __init__(
        self,
        provider_id: str = "mock",
        responses: list[ProviderResponse] | None = None,
    ) -> None:
        self.id = provider_id
        self.kind = "mock"
        self.capabilities = ProviderCapabilities(supports_tools=True, supports_json_mode=True, local_only=True)
        self._responses = list(responses or [])
        self.calls: list[list[ProviderMessage]] = []

    async def health(self) -> dict[str, Any]:
        return {"ok": True, "provider": self.id, "kind": self.kind}

    async def list_models(self) -> list[str]:
        return ["mock-v1"]

    async def generate(
        self,
        messages: list[ProviderMessage],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> ProviderResponse:
        self.calls.append(messages)
        if self._responses:
            return self._responses.pop(0)
        return ProviderResponse(
            content='{"summary": "MockProvider default completion.", "claims": []}',
            model=model or "mock-v1",
            provider_id=self.id,
            tool_calls=[] if not tools else [ToolCallRequest(id="call_1", name="fs.list", arguments={"rel_path": "."})],
            tokens_in=20,
            tokens_out=15,
        )
