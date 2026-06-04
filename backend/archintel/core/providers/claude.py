"""Claude (Anthropic) LLM provider — primary (docs/02 §2.5)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)
from archintel.core.providers.base import (
    NonRetryableProviderError,
    RetryableProviderError,
)


class ClaudeProvider:
    """Anthropic Claude provider.

    The `anthropic` SDK is imported lazily so the package imports cleanly even when the
    SDK or an API key is absent (e.g. embedding-only / offline test runs).
    """

    name = "claude"

    def __init__(self, api_key: str, model: str = "claude-opus-4-8") -> None:
        self._api_key = api_key
        self._model = model
        self._client = None  # lazily constructed

    def _ensure_client(self):  # noqa: ANN202 - returns an anthropic client
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise NonRetryableProviderError("ANTHROPIC_API_KEY is not set")
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on env
            raise NonRetryableProviderError(
                "anthropic SDK not installed; `uv pip install anthropic`"
            ) from exc
        self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def _map_error(self, exc: Exception) -> Exception:
        """Map an SDK exception to a standard retryable/non-retryable error."""
        try:
            import anthropic
        except ImportError:
            return RetryableProviderError(str(exc))
        if isinstance(exc, (anthropic.APITimeoutError, anthropic.RateLimitError)):
            return RetryableProviderError(str(exc))
        if isinstance(exc, anthropic.APIStatusError):
            status = getattr(exc, "status_code", 500)
            if 500 <= status < 600:
                return RetryableProviderError(str(exc))
            return NonRetryableProviderError(str(exc))
        if isinstance(exc, anthropic.APIConnectionError):
            return RetryableProviderError(str(exc))
        return NonRetryableProviderError(str(exc))

    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> Completion:
        client = self._ensure_client()
        mdl = model or self._model
        try:
            resp = client.messages.create(
                model=mdl,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system or "",
                messages=[{"role": m["role"], "content": m["content"]} for m in messages],
            )
        except Exception as exc:  # noqa: BLE001 - mapped to standard errors
            raise self._map_error(exc) from exc

        text = "".join(
            block.text for block in resp.content if getattr(block, "type", "") == "text"
        )
        usage = {
            "prompt_tokens": getattr(resp.usage, "input_tokens", 0),
            "completion_tokens": getattr(resp.usage, "output_tokens", 0),
        }
        return Completion(
            text=text,
            model=mdl,
            provider=self.name,
            usage=usage,
            stop_reason=getattr(resp, "stop_reason", None),
        )

    async def stream(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> AsyncIterator[CompletionChunk]:
        client = self._ensure_client()
        mdl = model or self._model
        try:
            with client.messages.stream(
                model=mdl,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system or "",
                messages=[{"role": m["role"], "content": m["content"]} for m in messages],
            ) as stream:
                for text in stream.text_stream:
                    yield CompletionChunk(delta=text, done=False)
                final = stream.get_final_message()
                usage = {
                    "prompt_tokens": getattr(final.usage, "input_tokens", 0),
                    "completion_tokens": getattr(final.usage, "output_tokens", 0),
                }
                yield CompletionChunk(delta="", done=True, usage=usage)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            streaming=True,
            tools=True,
            vision=True,
            context_window=200_000,
            max_output_tokens=8_192,
        )
