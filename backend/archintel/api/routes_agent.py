"""Agent-loop endpoints — POST /agent-chat, GET /agent/providers (doc 31 §31.9)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from archintel.core.agent.factory import ADAPTER_NAMES, build_adapter, default_adapter
from archintel.core.agent.loop import AgentLoop
from archintel.core.agent.registry import build_default_registry
from archintel.core.agent.types import (
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from archintel.deps import get_engine

router = APIRouter(tags=["agent"])

# Singleton registry — built once per process
_registry = None


def _get_registry():  # noqa: ANN202
    global _registry  # noqa: PLW0603
    if _registry is None:
        _registry = build_default_registry()
    return _registry


class AgentChatRequest(BaseModel):
    repo_id: str = ""
    question: str
    provider: str = ""   # override AGENT_LLM_PROVIDER
    model: str = ""      # override the provider's default model
    max_rounds: int = 0  # 0 = use server default
    stream: bool = True


class AgentProviderInfo(BaseModel):
    name: str
    model: str
    configured: bool


class AgentProvidersResponse(BaseModel):
    default_provider: str
    providers: list[AgentProviderInfo]


def _event_to_sse(event: Any) -> str:
    data: dict[str, Any]
    if isinstance(event, ToolCallEvent):
        data = {"kind": "tool_call", "tool": event.tool, "args": event.args}
    elif isinstance(event, ToolResultEvent):
        result_str = event.result if isinstance(event.result, str) else json.dumps(
            event.result, default=str
        )
        data = {"kind": "tool_result", "tool": event.tool, "result": result_str[:500]}
    elif isinstance(event, TokenEvent):
        data = {"kind": "token", "delta": event.delta}
    elif isinstance(event, DoneEvent):
        data = {
            "kind": "done",
            "answer": event.answer,
            "rounds": event.rounds,
            "truncated": event.truncated,
            "cost_usd": event.cost_usd,
            "provider_used": event.provider_used,
            "model_used": event.model_used,
        }
    elif isinstance(event, ErrorEvent):
        data = {"kind": "error", "message": event.message}
    else:
        data = {"kind": "unknown"}
    return f"data: {json.dumps(data)}\n\n"


@router.post("/agent-chat")
async def agent_chat(
    req: AgentChatRequest,
    engine: Annotated[Any, Depends(get_engine)],
) -> StreamingResponse:
    """Run the agentic loop and stream AgentEvents as SSE.

    The agent picks which MCP tools to call (list_gaps, repo_graph, repo_history…),
    executes them, feeds results back to the LLM, and repeats until it has a
    final answer or hits max_rounds.
    """
    settings = engine.settings
    registry = _get_registry()

    # Build adapter — allow per-request provider/model override
    if req.provider:
        adapter = build_adapter(req.provider, settings)
    else:
        adapter = default_adapter(settings)
    if req.model:
        adapter.model = req.model

    max_rounds = req.max_rounds or settings.agent_max_rounds
    loop = AgentLoop(adapter, registry, max_rounds=max_rounds)

    # Prepend repo context to the question if a repo_id is given
    question = req.question
    if req.repo_id:
        question = f"[Repo: {req.repo_id}]\n\n{req.question}"

    async def generate() -> AsyncIterator[str]:
        for event in loop.stream(question):
            yield _event_to_sse(event)
            if isinstance(event, (DoneEvent, ErrorEvent)):
                break

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.get("/agent/providers", response_model=AgentProvidersResponse)
def agent_providers(
    engine: Annotated[Any, Depends(get_engine)],
) -> AgentProvidersResponse:
    """List configured agent providers and whether they have credentials set."""
    settings = engine.settings
    default = settings.agent_llm_provider or settings.llm_provider

    configured_map = {
        "groq": bool(settings.groq_api_key),
        "anthropic": bool(settings.anthropic_api_key),
        "openai": bool(settings.agent_openai_api_key),
        "ollama": True,  # always available (local daemon; no key)
    }
    model_map = {
        "groq": settings.groq_model,
        "anthropic": settings.agent_anthropic_model,
        "openai": settings.agent_openai_model,
        "ollama": settings.agent_ollama_model,
    }

    return AgentProvidersResponse(
        default_provider=default,
        providers=[
            AgentProviderInfo(
                name=n,
                model=model_map[n],
                configured=configured_map[n],
            )
            for n in ADAPTER_NAMES
        ],
    )
