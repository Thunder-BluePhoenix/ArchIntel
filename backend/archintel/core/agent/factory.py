"""Build ToolCallingAdapters from config (doc 31 §31.8)."""

from __future__ import annotations

from archintel.config import Settings
from archintel.core.agent.adapters.anthropic import AnthropicAdapter
from archintel.core.agent.adapters.base import ToolCallingAdapter
from archintel.core.agent.adapters.groq import GroqAdapter
from archintel.core.agent.adapters.ollama import OllamaAdapter
from archintel.core.agent.adapters.openai import OpenAIAdapter

ADAPTER_NAMES = ("groq", "anthropic", "openai", "ollama")


def build_adapter(name: str, settings: Settings) -> ToolCallingAdapter:
    """Construct a ToolCallingAdapter by provider name."""
    name = name.lower()
    if name == "groq":
        return GroqAdapter(settings.groq_api_key, settings.groq_model)
    if name == "anthropic":
        return AnthropicAdapter(settings.anthropic_api_key, settings.agent_anthropic_model)
    if name == "openai":
        return OpenAIAdapter(settings.agent_openai_api_key, settings.agent_openai_model)
    if name == "ollama":
        return OllamaAdapter(settings.agent_ollama_model, base_url=settings.ollama_base_url)
    raise ValueError(
        f"Unknown agent provider {name!r}. Supported: {', '.join(ADAPTER_NAMES)}"
    )


def default_adapter(settings: Settings) -> ToolCallingAdapter:
    """Return the default adapter from AGENT_LLM_PROVIDER env (falls back to groq)."""
    provider = settings.agent_llm_provider or settings.llm_provider
    return build_adapter(provider, settings)
