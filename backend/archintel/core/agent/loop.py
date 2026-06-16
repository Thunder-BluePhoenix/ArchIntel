"""AgentLoop — drives the tool-calling agentic loop (doc 31 §31.4)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from archintel.core.agent.adapters.base import ToolCallingAdapter
from archintel.core.agent.registry import MCPRegistry
from archintel.core.agent.types import (
    AgentEvent,
    AgentResult,
    DoneEvent,
    ErrorEvent,
    FinalAnswer,
    Message,
    TokenEvent,
    ToolCall,
    ToolCallEvent,
    ToolResultEvent,
)

AGENT_SYSTEM_PROMPT = """\
You are ArchIntel, an expert codebase intelligence assistant.
You have access to tools that let you index repositories, retrieve code, analyse gaps,
explore call graphs, and search commit history. Use them to give accurate, grounded answers.

Guidelines:
- Always call the most specific tool available rather than guessing from context.
- When asked about gaps or problems, call archintel_list_gaps before answering.
- When asked about code structure, call archintel_repo_graph.
- For questions about recent changes, call archintel_repo_history.
- Keep answers concise and cite specific files/symbols from tool results.
- Do not call archintel_chat from within this agent loop — use the direct tools instead.\
"""

# Exclude recursive tool to prevent the agent calling chat from within the agent loop
_EXCLUDED_TOOLS = {"archintel_chat"}


class AgentLoop:
    """Orchestrates the tool-calling loop between an LLM adapter and an MCP registry."""

    def __init__(
        self,
        adapter: ToolCallingAdapter,
        registry: MCPRegistry,
        *,
        max_rounds: int = 8,
        system_prompt: str = AGENT_SYSTEM_PROMPT,
        cost_per_token: float = 0.0,  # USD per token (for cost tracking)
    ) -> None:
        self._adapter = adapter
        self._registry = registry
        self._max_rounds = max_rounds
        self._system = system_prompt
        self._cost_per_token = cost_per_token

    def _tools(self):  # noqa: ANN202
        return [t for t in self._registry.all_tools() if t.name not in _EXCLUDED_TOOLS]

    def run(self, question: str) -> AgentResult:
        """Synchronous agentic loop. Returns final answer + full tool trace."""
        messages: list[Message] = [Message(role="user", content=question)]
        tool_trace: list[dict[str, Any]] = []
        total_tokens = 0
        tools = self._tools()

        for round_num in range(self._max_rounds):
            outcome = self._adapter.complete_with_tools(
                messages, tools, system=self._system
            )

            if isinstance(outcome, FinalAnswer):
                total_tokens += outcome.prompt_tokens + outcome.completion_tokens
                return AgentResult(
                    answer=outcome.text,
                    tool_trace=tool_trace,
                    rounds=round_num + 1,
                    truncated=False,
                    cost_usd=total_tokens * self._cost_per_token,
                    provider_used=self._adapter.name,
                    model_used=self._adapter.model,
                )

            # ToolCall
            tc: ToolCall = outcome
            tool_trace.append({"tool": tc.tool_name, "args": tc.args})

            # Append the assistant's tool-call turn
            messages.append(Message(
                role="assistant",
                content=f"[calling {tc.tool_name}]",
            ))

            # Execute the tool
            try:
                result = self._registry.call_tool(tc.tool_name, tc.args)
            except Exception as exc:  # noqa: BLE001
                result = f"Tool error: {exc}"

            tool_trace[-1]["result_snippet"] = str(result)[:200]

            # Append the tool result
            messages.append(Message(
                role="tool",
                content=str(result),
                tool_call_id=tc.call_id,
                tool_name=tc.tool_name,
            ))

        # max_rounds reached — ask for a summary with what we have
        outcome = self._adapter.complete_with_tools(messages, [], system=self._system)
        answer = outcome.text if isinstance(outcome, FinalAnswer) else (
            "Maximum reasoning rounds reached. Here is a partial answer based on tool results."
        )
        return AgentResult(
            answer=answer,
            tool_trace=tool_trace,
            rounds=self._max_rounds,
            truncated=True,
            cost_usd=total_tokens * self._cost_per_token,
            provider_used=self._adapter.name,
            model_used=self._adapter.model,
        )

    def stream(self, question: str) -> Iterator[AgentEvent]:
        """Streaming variant — yields AgentEvents as they happen."""
        messages: list[Message] = [Message(role="user", content=question)]
        total_tokens = 0
        tools = self._tools()
        answer = ""

        try:
            round_num = 0
            for round_num in range(self._max_rounds):  # noqa: B007
                outcome = self._adapter.complete_with_tools(
                    messages, tools, system=self._system
                )

                if isinstance(outcome, FinalAnswer):
                    total_tokens += outcome.prompt_tokens + outcome.completion_tokens
                    answer = outcome.text
                    # Yield the answer as tokens (one chunk for sync adapters)
                    yield TokenEvent(delta=outcome.text)
                    break

                tc: ToolCall = outcome
                yield ToolCallEvent(tool=tc.tool_name, args=tc.args)

                messages.append(Message(
                    role="assistant",
                    content=f"[calling {tc.tool_name}]",
                ))

                try:
                    result = self._registry.call_tool(tc.tool_name, tc.args)
                except Exception as exc:  # noqa: BLE001
                    result = f"Tool error: {exc}"

                yield ToolResultEvent(tool=tc.tool_name, result=result)

                messages.append(Message(
                    role="tool",
                    content=str(result),
                    tool_call_id=tc.call_id,
                    tool_name=tc.tool_name,
                ))
            else:
                # max_rounds exhausted
                outcome = self._adapter.complete_with_tools(
                    messages, [], system=self._system
                )
                answer = outcome.text if isinstance(outcome, FinalAnswer) else ""
                yield TokenEvent(delta=answer)
                yield DoneEvent(
                    answer=answer,
                    rounds=self._max_rounds,
                    truncated=True,
                    cost_usd=total_tokens * self._cost_per_token,
                    provider_used=self._adapter.name,
                    model_used=self._adapter.model,
                )
                return

            yield DoneEvent(
                answer=answer,
                rounds=round_num + 1,
                truncated=False,
                cost_usd=total_tokens * self._cost_per_token,
                provider_used=self._adapter.name,
                model_used=self._adapter.model,
            )

        except Exception as exc:  # noqa: BLE001
            yield ErrorEvent(message=str(exc))
