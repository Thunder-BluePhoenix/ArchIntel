"""Build providers from configuration (docs/24 §4 step 5)."""

from __future__ import annotations

from archintel.config import Settings
from archintel.core.providers.base import EmbeddingProvider, LLMProvider
from archintel.core.providers.claude import ClaudeProvider
from archintel.core.providers.embeddings import (
    LocalHashEmbeddingProvider,
    SentenceTransformerEmbeddingProvider,
)
from archintel.core.providers.fallback import FallbackLLMProvider
from archintel.core.providers.gemini import GeminiProvider
from archintel.core.providers.groq import GroqProvider
from archintel.core.providers.ollama import OllamaProvider

LLM_PROVIDERS = ("claude", "groq", "gemini", "ollama")


def build_one_llm(name: str, settings: Settings) -> LLMProvider:
    """Construct a single named LLM provider."""
    name = name.lower()
    if name == "claude":
        return ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    if name == "groq":
        return GroqProvider(settings.groq_api_key, settings.groq_model)
    if name == "gemini":
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    if name == "ollama":
        return OllamaProvider(settings.ollama_model, base_url=settings.ollama_base_url)
    raise ValueError(
        f"Unsupported LLM provider {name!r} (supported: {', '.join(LLM_PROVIDERS)})."
    )


def build_llm(settings: Settings) -> LLMProvider:
    """Construct the configured LLM provider, wrapping the fallback chain if set.

    `LLM_FALLBACK_CHAIN` (comma-separated, e.g. `claude,gemini,ollama`) builds a
    FallbackLLMProvider that fails over in order (docs/02 §2.5). Empty ⇒ just `LLM_PROVIDER`.
    SYNAPSEOS_MODE pins the local Ollama code model — zero external calls (docs/22 §22.6).
    """
    if settings.synapseos_mode:
        return OllamaProvider(settings.ollama_code_model, base_url=settings.ollama_base_url)
    chain = [p.strip() for p in settings.llm_fallback_chain.split(",") if p.strip()]
    if chain:
        return FallbackLLMProvider([build_one_llm(p, settings) for p in chain])
    return build_one_llm(settings.llm_provider, settings)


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
