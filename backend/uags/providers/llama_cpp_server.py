"""Local llama.cpp HTTP server adapter targeting loopback 127.0.0.1:8080 (Ch. 15)."""

from __future__ import annotations

from uags.providers.openai_compatible import OpenAICompatibleProvider


class LlamaCppServerProvider(OpenAICompatibleProvider):
    """Convenience subclass defaulting to llama.cpp loopback server port 8080."""

    def __init__(
        self,
        provider_id: str = "llama_cpp_server",
        base_url: str = "http://127.0.0.1:8080/v1",
        timeout_s: float = 60.0,
    ) -> None:
        super().__init__(
            provider_id=provider_id,
            kind="llama_cpp_server",
            base_url=base_url,
            timeout_s=timeout_s,
            network_allowed=False,
            default_model="local-gguf",
        )
