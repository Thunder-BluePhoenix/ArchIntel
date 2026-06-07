"""Chat orchestration (docs/09 §9.4). Phase 0: retrieve → prompt → LLM → response.

No graph expansion or gap injection yet (Phase 3). Streaming and non-streaming paths
share the same retrieval + prompt assembly.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator

from archintel.core.models.chat import ChatRequest, ChatResponse, Citation
from archintel.core.models.provider import CompletionChunk
from archintel.core.providers.base import LLMProvider
from archintel.core.reasoning.prompts import ACTIVE_SYSTEM_PROMPT, build_chat_prompt
from archintel.core.retrieval.retriever import Retriever


class ChatOrchestrator:
    """Turn a ChatRequest into a grounded answer with citations."""

    def __init__(self, retriever: Retriever, llm: LLMProvider) -> None:
        self._retriever = retriever
        self._llm = llm

    def _prepare(
        self, req: ChatRequest, repo_name: str, commit_sha: str
    ) -> tuple[str, list[Citation]]:
        """Run retrieval and build the user-turn prompt."""
        ctx = self._retriever.retrieve(
            req.repo_id, req.message, req.top_k, expand_hops=req.expand_hops
        )
        prompt = build_chat_prompt(
            repo_name=repo_name,
            commit_sha=commit_sha,
            chunks_block=ctx.chunks_block,
            question=req.message,
            history=[m.model_dump() for m in req.history],
        )
        return prompt, ctx.citations

    def answer(self, req: ChatRequest, *, repo_name: str, commit_sha: str) -> ChatResponse:
        """Non-streaming answer."""
        started = time.time()
        prompt, citations = self._prepare(req, repo_name, commit_sha)
        completion = self._llm.complete(
            [{"role": "user", "content": prompt}],
            system=ACTIVE_SYSTEM_PROMPT,
            max_tokens=1024,
        )
        return ChatResponse(
            repo_id=req.repo_id,
            answer=completion.text,
            citations=citations,
            provider_used=completion.provider,
            model_used=completion.model,
            usage=completion.usage,
            latency_ms=int((time.time() - started) * 1000),
        )

    async def stream(
        self, req: ChatRequest, *, repo_name: str, commit_sha: str
    ) -> AsyncIterator[tuple[str, object]]:
        """Yield ("citations", [...]) first, then ("token", delta)*, then ("done", ChatResponse).

        Matches the SSE event sequence in docs/05 §5.3.
        """
        started = time.time()
        prompt, citations = self._prepare(req, repo_name, commit_sha)
        yield "citations", citations

        parts: list[str] = []
        usage: dict[str, int] = {}
        try:
            async for chunk in self._llm.stream(
                [{"role": "user", "content": prompt}],
                system=ACTIVE_SYSTEM_PROMPT,
                max_tokens=1024,
            ):
                assert isinstance(chunk, CompletionChunk)
                if chunk.delta:
                    parts.append(chunk.delta)
                    yield "token", chunk.delta
                if chunk.done and chunk.usage:
                    usage = chunk.usage
        except Exception as exc:  # noqa: BLE001 - surfaced to the client as an SSE error event
            # Mid-stream failure (provider drop/timeout). Emit a terminal error event so the
            # client can show "response interrupted" + retry (docs/26 §3e) rather than hang.
            yield "error", {
                "message": str(exc),
                "partial": "".join(parts),
                "type": exc.__class__.__name__,
            }
            return

        response = ChatResponse(
            repo_id=req.repo_id,
            answer="".join(parts),
            citations=citations,
            provider_used=self._llm.name,
            model_used=getattr(self._llm, "_model", ""),
            usage=usage,
            latency_ms=int((time.time() - started) * 1000),
        )
        yield "done", response
