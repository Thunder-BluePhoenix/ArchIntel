"""Ollama LLM provider — local/offline last resort (docs/02 §2.5, docs/26 §3).

Talks to a local Ollama daemon (`/api/chat`) over httpx — no API key, no external calls.
Streaming is NDJSON (one JSON object per line), not SSE. A connection error means the daemon
isn't running; mapped to RetryableProviderError so a chain can advance (though Ollama is
usually the final hop).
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


class OllamaProvider:
    """Ollama chat provider (local daemon)."""

    name = "ollama"

    def __init__(
        self,
        model: str = "llama3.1",
        *,
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client = client  # injectable for tests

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
            return RetryableProviderError(f"ollama http {status}: {body[:200]}")
        return NonRetryableProviderError(f"ollama http {status}: {body[:200]}")

    @staticmethod
    def _usage(data: dict) -> dict[str, int]:
        return {
            "prompt_tokens": int(data.get("prompt_eval_count", 0)),
            "completion_tokens": int(data.get("eval_count", 0)),
        }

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
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        client = self._sync_client()
        own = self._client is None
        try:
            resp = client.post(f"{self._base_url}/api/chat", json=payload)
            if resp.status_code >= 400:
                raise self._map_status(resp.status_code, resp.text)
            data = resp.json()
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"ollama timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"ollama unreachable: {exc}") from exc
        finally:
            if own:
                client.close()
        text = (data.get("message") or {}).get("content", "") or ""
        return Completion(
            text=text, model=mdl, provider=self.name,
            usage=self._usage(data), stop_reason=data.get("done_reason"),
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
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        usage: dict[str, int] = {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST", f"{self._base_url}/api/chat", json=payload
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise self._map_status(resp.status_code, body)
                    async for line in resp.aiter_lines():  # NDJSON, one object per line
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        delta = (event.get("message") or {}).get("content", "")
                        if delta:
                            yield CompletionChunk(delta=delta, done=False)
                        if event.get("done"):
                            usage = self._usage(event)
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"ollama timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"ollama unreachable: {exc}") from exc
        yield CompletionChunk(delta="", done=True, usage=usage)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            streaming=True, tools=False, vision=False,
            context_window=8_192, max_output_tokens=4_096,
        )
