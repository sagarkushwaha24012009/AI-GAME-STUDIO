"""OpenAI-compatible HTTP adapter gated by `network_allowed` for remote endpoints (Ch. 15)."""

from __future__ import annotations

import json
from typing import Any

import httpx

from uags.errors import AppError, ErrorCode
from uags.providers.base import (
    ProviderCapabilities,
    ProviderMessage,
    ProviderResponse,
    ToolCallRequest,
    is_loopback_url,
)


class OpenAICompatibleProvider:
    """Client for OpenAI-compatible `/v1` endpoints (remote requires `network_allowed`)."""

    def __init__(
        self,
        *,
        provider_id: str,
        kind: str = "openai_compatible",
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        network_allowed: bool = False,
        default_model: str = "gpt-4o-mini",
    ) -> None:
        self.id = provider_id
        self.kind = kind
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.default_model = default_model
        local = is_loopback_url(self.base_url)
        self.capabilities = ProviderCapabilities(
            supports_tools=True,
            supports_json_mode=True,
            streaming=False,
            local_only=local,
            context_limit=16384,
        )
        if not local and not network_allowed:
            raise AppError(
                ErrorCode.NET_001,
                f"Remote provider {provider_id!r} ({self.base_url}) blocked while network_enabled=False",
            )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/models", headers=self._headers())
                r.raise_for_status()
                models = [str(m.get("id", "")) for m in r.json().get("data", [])]
                return {"ok": True, "provider": self.id, "kind": self.kind, "models": models}
        except Exception as exc:
            return {"ok": False, "provider": self.id, "kind": self.kind, "error": str(exc)}

    async def list_models(self) -> list[str]:
        info = await self.health()
        return list(info.get("models", []))

    async def generate(
        self,
        messages: list[ProviderMessage],
        *,
        model: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> ProviderResponse:
        chosen = model or self.default_model
        payload: dict[str, Any] = {
            "model": chosen,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                )
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as exc:
            raise AppError(ErrorCode.PROV_002, f"Provider {self.id!r} request failed: {exc}") from exc

        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") or {}
        usage = data.get("usage") or {}
        tool_reqs: list[ToolCallRequest] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_reqs.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"call_{idx}"),
                    name=str(fn.get("name") or ""),
                    arguments=args if isinstance(args, dict) else {},
                )
            )
        return ProviderResponse(
            content=str(msg.get("content") or ""),
            model=chosen,
            provider_id=self.id,
            tool_calls=tool_reqs,
            tokens_in=int(usage.get("prompt_tokens") or 0),
            tokens_out=int(usage.get("completion_tokens") or 0),
            finish_reason=str(choices[0].get("finish_reason") or "stop"),
            raw=data,
        )
