"""Anthropic adapter — tool_use block translation (doc 31 §31.3.1)."""

from __future__ import annotations

from typing import Any

import httpx

from archintel.core.agent.types import FinalAnswer, MCPTool, Message, ToolCall

DEFAULT_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"


class AnthropicAdapter:
    """Tool-calling adapter for Claude (Anthropic tool_use API)."""

    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-6",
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
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    @staticmethod
    def _to_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
        """Convert internal Message list to Anthropic's message format."""
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "tool":
                # tool results in Anthropic format go as user messages with tool_result content
                out.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": m.tool_call_id or "",
                            "content": m.content,
                        }
                    ],
                })
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    @staticmethod
    def _to_anthropic_tools(tools: list[MCPTool]) -> list[dict[str, Any]]:
        # Anthropic uses input_schema instead of parameters
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in tools
        ]

    def complete_with_tools(
        self,
        messages: list[Message],
        tools: list[MCPTool],
        *,
        system: str = "",
        max_tokens: int = 2048,
    ) -> ToolCall | FinalAnswer:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._to_anthropic_messages(messages),
            "max_tokens": max_tokens,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = self._to_anthropic_tools(tools)

        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/messages",
                headers=self._headers(),
                json=payload,
            )
            resp.raise_for_status()

        data = resp.json()
        usage = data.get("usage", {})

        # Scan content blocks for tool_use
        for block in data.get("content", []):
            if block.get("type") == "tool_use":
                return ToolCall(
                    tool_name=block["name"],
                    args=block.get("input", {}),
                    call_id=block.get("id", ""),
                )

        # No tool_use block → final text answer
        text = " ".join(
            b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"
        )
        return FinalAnswer(
            text=text,
            prompt_tokens=usage.get("input_tokens", 0),
            completion_tokens=usage.get("output_tokens", 0),
        )
