"""Shared types for the agent loop (doc 31 §31.3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class MCPTool:
    """A single tool exposed by an MCP server."""
    name: str
    description: str
    input_schema: dict[str, Any]  # JSON Schema


@dataclass
class Message:
    role: Literal["user", "assistant", "tool"]
    content: str
    tool_call_id: str | None = None  # for role=="tool" result messages
    tool_name: str | None = None     # for role=="tool" result messages


@dataclass
class ToolCall:
    """The LLM wants to call a tool."""
    tool_name: str
    args: dict[str, Any]
    call_id: str = ""  # provider-assigned ID (used by some APIs to correlate results)


@dataclass
class FinalAnswer:
    """The LLM produced a final text answer (no more tool calls needed)."""
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class AgentResult:
    """Returned by AgentLoop.run()."""
    answer: str
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    rounds: int = 0
    truncated: bool = False
    cost_usd: float = 0.0
    provider_used: str = ""
    model_used: str = ""


# ── streaming event types ──

@dataclass
class ToolCallEvent:
    kind: Literal["tool_call"] = "tool_call"
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResultEvent:
    kind: Literal["tool_result"] = "tool_result"
    tool: str = ""
    result: Any = None


@dataclass
class TokenEvent:
    kind: Literal["token"] = "token"
    delta: str = ""


@dataclass
class DoneEvent:
    kind: Literal["done"] = "done"
    answer: str = ""
    rounds: int = 0
    truncated: bool = False
    cost_usd: float = 0.0
    provider_used: str = ""
    model_used: str = ""


@dataclass
class ErrorEvent:
    kind: Literal["error"] = "error"
    message: str = ""


AgentEvent = ToolCallEvent | ToolResultEvent | TokenEvent | DoneEvent | ErrorEvent
