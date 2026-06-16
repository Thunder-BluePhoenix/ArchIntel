"""Groq adapter — OpenAI-compatible tool calling (doc 31 §31.3.1)."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from archintel.core.agent.types import FinalAnswer, MCPTool, Message, ToolCall

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
_MAX_RETRIES = 4
_RETRY_BASE_S = 2.0   # 2 s, 4 s, 8 s, 16 s


class GroqAdapter:
    """Tool-calling adapter for Groq (OpenAI-compatible function calling)."""

    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _to_openai_messages(messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "tool":
                out.append({
                    "role": "tool",
                    "tool_call_id": m.tool_call_id or "",
                    "content": m.content,
                })
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    @staticmethod
    def _to_openai_tools(tools: list[MCPTool]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                },
            }
            for t in tools
        ]

    def _post_with_retry(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST to the completions endpoint; retry on 429 with exponential backoff."""
        url = f"{self._base_url}/chat/completions"
        headers = self._headers()
        last_exc: Exception | None = None

        for attempt in range(_MAX_RETRIES):
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(url, headers=headers, json=payload)

            if resp.status_code == 429:
                # Honour retry-after header when present; fall back to backoff
                retry_after = (
                    resp.headers.get("retry-after")
                    or resp.headers.get("x-ratelimit-reset-requests")
                )
                try:
                    wait = float(retry_after) if retry_after else _RETRY_BASE_S * (2 ** attempt)
                except (ValueError, TypeError):
                    wait = _RETRY_BASE_S * (2 ** attempt)
                wait = min(wait, 60.0)
                last_exc = httpx.HTTPStatusError(
                    f"429 rate-limited (retry {attempt + 1}/{_MAX_RETRIES}, waiting {wait:.0f}s)",
                    request=resp.request,
                    response=resp,
                )
                time.sleep(wait)
                continue

            resp.raise_for_status()
            return resp.json()

        raise last_exc or RuntimeError("Groq request failed after max retries")

    def complete_with_tools(
        self,
        messages: list[Message],
        tools: list[MCPTool],
        *,
        system: str = "",
        max_tokens: int = 2048,
    ) -> ToolCall | FinalAnswer:
        all_messages: list[dict[str, Any]] = []
        if system:
            all_messages.append({"role": "system", "content": system})
        all_messages.extend(self._to_openai_messages(messages))

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": all_messages,
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = self._to_openai_tools(tools)
            payload["tool_choice"] = "auto"

        data = self._post_with_retry(payload)
        choice = data["choices"][0]
        msg = choice["message"]
        usage = data.get("usage", {})

        if msg.get("tool_calls"):
            tc = msg["tool_calls"][0]
            return ToolCall(
                tool_name=tc["function"]["name"],
                args=json.loads(tc["function"]["arguments"] or "{}"),
                call_id=tc.get("id", ""),
            )

        return FinalAnswer(
            text=msg.get("content") or "",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        )
