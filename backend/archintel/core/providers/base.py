"""Provider protocols + standard error types (docs/02 §2.5, docs/24 §4).

Concrete providers map vendor SDK exceptions to RetryableProviderError /
NonRetryableProviderError so the fallback chain (Phase 7) can decide whether to advance.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Sequence
from typing import Protocol, runtime_checkable

from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)


class ProviderError(Exception):
    """Base class for provider failures."""


class RetryableProviderError(ProviderError):
    """Transient failure (timeout, 5xx, rate-limit after backoff). Advance the chain."""


class NonRetryableProviderError(ProviderError):
    """Permanent failure (auth/validation, 4xx). Do not advance; surface it."""


@runtime_checkable
class LLMProvider(Protocol):
    """Uniform interface over chat LLMs."""

    name: str

    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> Completion:
        """Single-shot completion."""
        ...

    def stream(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> AsyncIterator[CompletionChunk]:
        """Stream completion deltas, ending with a chunk where done=True."""
        ...

    def capabilities(self) -> ProviderCapabilities:
        """Report streaming/tools/context-window for this provider."""
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Uniform interface over text embedders."""

    name: str
    dimension: int
    max_batch: int

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        """Embed a batch of texts into fixed-dimension vectors."""
        ...
