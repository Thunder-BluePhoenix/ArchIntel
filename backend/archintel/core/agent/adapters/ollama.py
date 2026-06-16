"""Ollama adapter — local models, OpenAI-compatible API (doc 31 §31.3.1)."""

from __future__ import annotations

from archintel.core.agent.adapters.groq import GroqAdapter

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "llama3.2"
# Ollama's OpenAI-compatible endpoint uses a placeholder key
_OLLAMA_API_KEY = "ollama"


class OllamaAdapter(GroqAdapter):
    """Tool-calling adapter for Ollama (local, zero external calls).

    Ollama serves an OpenAI-compatible /v1/chat/completions endpoint, so this
    is a thin subclass of GroqAdapter with a different base URL and dummy key.
    """

    name = "ollama"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 120.0,  # local models can be slow
    ) -> None:
        super().__init__(_OLLAMA_API_KEY, model, base_url=base_url, timeout=timeout)
