"""Build providers from configuration (docs/24 §4 step 5)."""

from __future__ import annotations

from archintel.config import Settings
from archintel.core.providers.base import EmbeddingProvider, LLMProvider
from archintel.core.providers.claude import ClaudeProvider
from archintel.core.providers.embeddings import LocalHashEmbeddingProvider
from archintel.core.providers.groq import GroqProvider


def build_llm(settings: Settings) -> LLMProvider:
    """Construct the configured LLM provider.

    Phase 0 supports Claude (primary) and Groq (OpenAI-compatible, added for testing/dev).
    Gemini/Ollama and the full fallback chain arrive in Phase 7.
    """
    provider = settings.llm_provider.lower()
    if provider == "claude":
        return ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    if provider == "groq":
        return GroqProvider(settings.groq_api_key, settings.groq_model)
    raise ValueError(
        f"Unsupported LLM_PROVIDER={provider!r} (Phase 0 supports 'claude' or 'groq'). "
        "Gemini/Ollama arrive in Phase 7."
    )


def build_embedder(settings: Settings) -> EmbeddingProvider:
    """Construct the configured embedding provider. Phase 0 supports the local hash embedder."""
    provider = settings.embedding_provider.lower()
    if provider == "local":
        return LocalHashEmbeddingProvider(settings.embedding_model, settings.embedding_dim)
    raise ValueError(
        f"Unsupported EMBEDDING_PROVIDER={provider!r} in Phase 0 (only 'local'). "
        "Hosted/sentence-transformer embedders arrive in Phase 1/7."
    )
