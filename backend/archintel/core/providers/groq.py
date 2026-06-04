"""Groq LLM provider (OpenAI-compatible API).

Added for testing/dev: Groq serves fast open models (llama, etc.) over an
OpenAI-compatible endpoint, so it lets the live /chat path run without an Anthropic key.
Implemented with httpx (already a dependency) — no new SDK. Follows the LLMProvider
contract in docs/24 §4: SDK/HTTP errors are mapped to the standard retryable /
non-retryable error types so the fallback chain (Phase 7) can decide whether to advance.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence

import httpx

from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)
from archintel.core.providers.base import (
    NonRetryableProviderError,
    RetryableProviderError,
)

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"


class GroqProvider:
    """Groq chat-completions provider (OpenAI-compatible)."""

    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client = client  # injectable for tests (MockTransport)

    # ── helpers ──
    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise NonRetryableProviderError("GROQ_API_KEY is not set")
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _build_messages(
        messages: Sequence[dict[str, str]], system: str | None
    ) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        if system:
            out.append({"role": "system", "content": system})
        out.extend({"role": m["role"], "content": m["content"]} for m in messages)
        return out

    @staticmethod
    def _map_status(status: int, body: str) -> Exception:
        if status == 429 or 500 <= status < 600:
            return RetryableProviderError(f"groq http {status}: {body[:200]}")
        return NonRetryableProviderError(f"groq http {status}: {body[:200]}")

    def _sync_client(self) -> httpx.Client:
        return self._client or httpx.Client(timeout=self._timeout)

    # ── LLMProvider ──
    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
    ) -> Completion:
        mdl = model or self._model
        payload = {
            "model": mdl,
            "messages": self._build_messages(messages, system),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        client = self._sync_client()
        own = self._client is None
        try:
            resp = client.post(
                f"{self._base_url}/chat/completions", json=payload, headers=self._headers()
            )
            if resp.status_code >= 400:
                raise self._map_status(resp.status_code, resp.text)
            data = resp.json()
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"groq timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"groq connection error: {exc}") from exc
        finally:
            if own:
                client.close()

        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content", "") or ""
        usage_raw = data.get("usage") or {}
        usage = {
            "prompt_tokens": int(usage_raw.get("prompt_tokens", 0)),
            "completion_tokens": int(usage_raw.get("completion_tokens", 0)),
        }
        return Completion(
            text=text,
            model=mdl,
            provider=self.name,
            usage=usage,
            stop_reason=choice.get("finish_reason"),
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
        mdl = model or self._model
        payload = {
            "model": mdl,
            "messages": self._build_messages(messages, system),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        usage: dict[str, int] = {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=self._headers(),
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise self._map_status(resp.status_code, body)
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data_str = line[len("data:"):].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if event.get("usage"):
                            u = event["usage"]
                            usage = {
                                "prompt_tokens": int(u.get("prompt_tokens", 0)),
                                "completion_tokens": int(u.get("completion_tokens", 0)),
                            }
                        choices = event.get("choices") or []
                        if choices:
                            delta = (choices[0].get("delta") or {}).get("content")
                            if delta:
                                yield CompletionChunk(delta=delta, done=False)
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"groq timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"groq connection error: {exc}") from exc
        yield CompletionChunk(delta="", done=True, usage=usage)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            streaming=True,
            tools=True,
            vision=False,
            context_window=128_000,
            max_output_tokens=8_192,
        )
