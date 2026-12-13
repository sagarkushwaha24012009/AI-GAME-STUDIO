"""Local Ollama HTTP adapter targeting loopback 127.0.0.1:11434 (Ch. 15)."""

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


class OllamaProvider:
    """Connects to a local Ollama daemon over HTTP."""

    kind = "ollama"
    capabilities = ProviderCapabilities(
        supports_tools=True,
        supports_json_mode=True,
        streaming=False,
        local_only=True,
        context_limit=8192,
    )

    def __init__(
        self,
        provider_id: str = "ollama",
        base_url: str = "http://127.0.0.1:11434",
        timeout_s: float = 60.0,
        allow_remote: bool = False,
    ) -> None:
        self.id = provider_id
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        if not allow_remote and not is_loopback_url(self.base_url):
            raise AppError(
                ErrorCode.NET_001,
                f"Ollama URL {self.base_url!r} is non-loopback while network_enabled=False",
            )

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                r.raise_for_status()
                models = [m.get("name", "") for m in r.json().get("models", [])]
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
        chosen = model or "qwen2.5-coder:7b"
        payload: dict[str, Any] = {
            "model": chosen,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(f"{self.base_url}/api/chat", json=payload)
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as exc:
            raise AppError(ErrorCode.PROV_002, f"Ollama request failed: {exc}") from exc

        msg = data.get("message") or {}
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
                    id=str(tc.get("id") or f"ollama_{idx}"),
                    name=str(fn.get("name") or ""),
                    arguments=args if isinstance(args, dict) else {},
                )
            )
        return ProviderResponse(
            content=str(msg.get("content") or ""),
            model=chosen,
            provider_id=self.id,
            tool_calls=tool_reqs,
            tokens_in=int(data.get("prompt_eval_count") or 0),
            tokens_out=int(data.get("eval_count") or 0),
            finish_reason="tool_calls" if tool_reqs else "stop",
            raw=data,
        )
