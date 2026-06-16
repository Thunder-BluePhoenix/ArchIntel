"""ToolCallingAdapter protocol — one implementation per LLM provider (doc 31 §31.3)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from archintel.core.agent.types import FinalAnswer, MCPTool, Message, ToolCall


@runtime_checkable
class ToolCallingAdapter(Protocol):
    """Given messages + available tools, return either a ToolCall or a FinalAnswer."""

    name: str    # "groq" | "anthropic" | "openai" | "ollama"
    model: str   # e.g. "llama-3.3-70b-versatile"

    def complete_with_tools(
        self,
        messages: list[Message],
        tools: list[MCPTool],
        *,
        system: str = "",
        max_tokens: int = 2048,
    ) -> ToolCall | FinalAnswer:
        """Single round: call the LLM and return what it wants to do next."""
        ...
