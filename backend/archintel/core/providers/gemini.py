"""Gemini LLM provider (Google Generative Language API) — cloud fallback (docs/02 §2.5).

httpx-based (no SDK), like the Groq provider. Maps chat roles to Gemini's schema
(assistant→model, system→systemInstruction) and HTTP errors to the standard retryable /
non-retryable types so the fallback chain can decide whether to advance.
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

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider:
    """Gemini generateContent provider."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.0-flash",
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client = client  # injectable for tests

    # ── helpers ──
    def _require_key(self) -> str:
        if not self._api_key:
            raise NonRetryableProviderError("GEMINI_API_KEY is not set")
        return self._api_key

    @staticmethod
    def _to_contents(messages: Sequence[dict[str, str]]) -> list[dict]:
        contents: list[dict] = []
        for m in messages:
            role = "model" if m["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        return contents

    def _payload(
        self, messages: Sequence[dict[str, str]], system: str | None,
        temperature: float, max_tokens: int,
    ) -> dict:
        body: dict = {
            "contents": self._to_contents(messages),
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    @staticmethod
    def _map_status(status: int, body: str) -> Exception:
        if status == 429 or 500 <= status < 600:
            return RetryableProviderError(f"gemini http {status}: {body[:200]}")
        return NonRetryableProviderError(f"gemini http {status}: {body[:200]}")

    @staticmethod
    def _usage(data: dict) -> dict[str, int]:
        u = data.get("usageMetadata") or {}
        return {
            "prompt_tokens": int(u.get("promptTokenCount", 0)),
            "completion_tokens": int(u.get("candidatesTokenCount", 0)),
        }

    @staticmethod
    def _text(data: dict) -> str:
        cands = data.get("candidates") or []
        if not cands:
            return ""
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts)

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
        url = f"{self._base_url}/models/{mdl}:generateContent?key={self._require_key()}"
        payload = self._payload(messages, system, temperature, max_tokens)
        client = self._sync_client()
        own = self._client is None
        try:
            resp = client.post(url, json=payload, headers={"Content-Type": "application/json"})
            if resp.status_code >= 400:
                raise self._map_status(resp.status_code, resp.text)
            data = resp.json()
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"gemini timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"gemini connection error: {exc}") from exc
        finally:
            if own:
                client.close()
        cands = data.get("candidates") or [{}]
        return Completion(
            text=self._text(data), model=mdl, provider=self.name,
            usage=self._usage(data), stop_reason=cands[0].get("finishReason"),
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
        url = (
            f"{self._base_url}/models/{mdl}:streamGenerateContent"
            f"?alt=sse&key={self._require_key()}"
        )
        payload = self._payload(messages, system, temperature, max_tokens)
        usage: dict[str, int] = {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST", url, json=payload, headers={"Content-Type": "application/json"}
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise self._map_status(resp.status_code, body)
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data_str = line[len("data:"):].strip()
                        if not data_str:
                            continue
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if event.get("usageMetadata"):
                            usage = self._usage(event)
                        delta = self._text(event)
                        if delta:
                            yield CompletionChunk(delta=delta, done=False)
        except httpx.TimeoutException as exc:
            raise RetryableProviderError(f"gemini timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RetryableProviderError(f"gemini connection error: {exc}") from exc
        yield CompletionChunk(delta="", done=True, usage=usage)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            streaming=True, tools=True, vision=True,
            context_window=1_000_000, max_output_tokens=8_192,
        )
