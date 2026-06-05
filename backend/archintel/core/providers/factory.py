"""Build providers from configuration (docs/24 §4 step 5)."""

from __future__ import annotations

from archintel.config import Settings
from archintel.core.providers.base import EmbeddingProvider, LLMProvider
from archintel.core.providers.claude import ClaudeProvider
from archintel.core.providers.embeddings import (
    LocalHashEmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
)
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
    """Construct the configured embedding provider.

    - `local`                  → dependency-free lexical hash embedder (default).
    - `sentence-transformers`  → real semantic embedder (optional dep, Phase 1 production).
    """
    provider = settings.embedding_provider.lower()
    if provider == "local":
        return LocalHashEmbeddingProvider(settings.embedding_model, settings.embedding_dim)
    if provider in ("sentence-transformers", "sentence_transformers", "st"):
        model = settings.embedding_model
        if model in ("", "hash-bow-512"):  # default placeholder → pick a real ST model
            model = "all-MiniLM-L6-v2"
        return SentenceTransformerEmbeddingProvider(model)
    raise ValueError(
        f"Unsupported EMBEDDING_PROVIDER={provider!r} "
        "(supported: 'local', 'sentence-transformers'). Hosted embedders arrive in Phase 7."
    )
