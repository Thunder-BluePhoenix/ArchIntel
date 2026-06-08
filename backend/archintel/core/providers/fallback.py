"""FallbackLLMProvider — ordered provider chain with graceful failover (docs/02 §2.5, docs/26 §3).

Tries each provider in order; advances on any `ProviderError` (a retryable failure, or a
permanent one like a missing key — cross-provider, a hard failure of A is still a reason to
try B). For streaming it only falls back **before the first token**; once tokens are emitted
it commits to that provider (we can't un-send a partial answer). Exposes the winning
provider's `name`/`_model` after each call so responses report what actually answered.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

import structlog

from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)
from archintel.core.providers.base import LLMProvider, ProviderError, RetryableProviderError

log = structlog.get_logger("archintel.providers.fallback")


class FallbackLLMProvider:
    """Resilient LLM that fails over through an ordered chain of providers."""

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        if not providers:
            raise ValueError("fallback chain needs at least one provider")
        self._providers = list(providers)
        self._primary = self._providers[0]
        self.name = self._primary.name
        self._model = getattr(self._primary, "_model", "")

    @property
    def chain(self) -> list[str]:
        return [p.name for p in self._providers]

    def _adopt(self, provider: LLMProvider) -> None:
        """Reflect the provider that actually answered (for provider_used/model_used)."""
        self.name = provider.name
        self._model = getattr(provider, "_model", "")

    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> Completion:
        last: ProviderError | None = None
        for i, p in enumerate(self._providers):
            try:
                result = p.complete(
                    messages, model=model, temperature=temperature,
                    max_tokens=max_tokens, system=system,
                )
                if i > 0:
                    log.info("fallback.used", provider=p.name, skipped=i)
                self._adopt(p)
                return result
            except ProviderError as exc:
                last = exc
                log.warning("fallback.advance", provider=p.name, error=str(exc),
                            has_next=i + 1 < len(self._providers))
        raise last or RetryableProviderError("all providers in the chain failed")

    async def stream(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> AsyncIterator[CompletionChunk]:
        last: ProviderError | None = None
        for i, p in enumerate(self._providers):
            emitted = False
            try:
                async for chunk in p.stream(
                    messages, model=model, temperature=temperature,
                    max_tokens=max_tokens, system=system,
                ):
                    if not emitted:
                        emitted = True
                        self._adopt(p)
                        if i > 0:
                            log.info("fallback.used", provider=p.name, skipped=i)
                    yield chunk
                return  # stream completed on this provider
            except ProviderError as exc:
                last = exc
                if emitted:
                    raise  # already streaming this provider — can't restart elsewhere
                log.warning("fallback.advance", provider=p.name, error=str(exc),
                            has_next=i + 1 < len(self._providers))
        raise last or RetryableProviderError("all providers in the chain failed")

    def capabilities(self) -> ProviderCapabilities:
        # advertise the primary's capabilities (what callers plan against)
        return self._primary.capabilities()
