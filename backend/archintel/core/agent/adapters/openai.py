"""OpenAI adapter — identical shape to Groq (doc 31 §31.3.1)."""

from __future__ import annotations

from archintel.core.agent.adapters.groq import GroqAdapter

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAIAdapter(GroqAdapter):
    """Tool-calling adapter for OpenAI (same wire format as Groq)."""

    name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
    ) -> None:
        super().__init__(api_key, model, base_url=base_url, timeout=timeout)
