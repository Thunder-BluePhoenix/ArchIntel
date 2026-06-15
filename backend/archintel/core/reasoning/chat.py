"""Chat orchestration (docs/09 §9.4): retrieve → graph-expand → gap-inject → LLM.

Streaming and non-streaming share the same retrieval + intent classification + gap
injection. Gap injection (Phase 3D) is gated by query intent and the adjacency gate.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator

from archintel.core.cost.meter import CostMeter
from archintel.core.graph.store import GraphStore
from archintel.core.models.chat import ChatRequest, ChatResponse, Citation, HoleSignalOut
from archintel.core.models.provider import Completion, CompletionChunk
from archintel.core.providers.base import EmbeddingProvider, LLMProvider
from archintel.core.reasoning import gap_inject
from archintel.core.reasoning.intent import classify
from archintel.core.reasoning.prompts import ACTIVE_SYSTEM_PROMPT, build_chat_prompt
from archintel.core.retrieval.retriever import Retriever
from archintel.core.store.chroma import ChromaStore
from archintel.core.store.gapstore import GapStore


class ChatOrchestrator:
    """Turn a ChatRequest into a grounded answer with citations + gap awareness."""

    def __init__(
        self,
        retriever: Retriever,
        llm: LLMProvider,
        gap_store: GapStore | None = None,
        *,
        graph: GraphStore | None = None,
        chroma: ChromaStore | None = None,
        embedder: EmbeddingProvider | None = None,
        meter: CostMeter | None = None,
    ) -> None:
        self._retriever = retriever
        self._llm = llm
        self._gaps = gap_store
        self._graph = graph
        self._chroma = chroma
        self._embedder = embedder
        self._meter = meter

    def _prepare(
        self, req: ChatRequest, repo_name: str, commit_sha: str
    ) -> tuple[str, list[Citation], list[str], HoleSignalOut | None, list[str]]:
        """Retrieve, classify intent, inject gaps, and build the user-turn prompt."""
        ctx = self._retriever.retrieve(
            req.repo_id, req.message, req.top_k, expand_hops=req.expand_hops
        )
        citations = list(ctx.citations)
        chunks_block = ctx.chunks_block
        gap_block = ""
        gaps_referenced: list[str] = []

        if self._gaps is not None and req.include_gaps:
            intent = classify(req.message, embedder=self._embedder)
            retrieved_ids = [c.chunk_id for c in ctx.citations]
            selected, confidence = gap_inject.select_gaps(
                self._gaps, req.repo_id, retrieved_ids, intent
            )
            injection = gap_inject.render(selected, confidence)
            gap_block = injection.block
            gaps_referenced = injection.gap_ids
            citations.extend(injection.citations)

            # gap-adjacent caller halo: show what depends on each gapped chunk (docs/09 §9.6)
            if selected and self._graph is not None and self._chroma is not None:
                present = {c.chunk_id for c in citations}
                halo_blocks, halo_cites = gap_inject.caller_halo(
                    self._graph, self._chroma, req.repo_id,
                    [g.primary_chunk_id for g in selected], present,
                )
                if halo_blocks:
                    chunks_block = f"{chunks_block}\n\n{chr(10).join(halo_blocks)}"
                    citations.extend(halo_cites)

        hole_note = ctx.hole_signal.note if ctx.hole_signal else ""
        prompt = build_chat_prompt(
            repo_name=repo_name,
            commit_sha=commit_sha,
            chunks_block=chunks_block,
            question=req.message,
            history=[m.model_dump() for m in req.history],
            gap_context_block=gap_block,
            hole_note=hole_note,
            commit_snippets=ctx.commit_snippets,
        )
        hole_out: HoleSignalOut | None = None
        if ctx.hole_signal is not None:
            hs = ctx.hole_signal
            hole_out = HoleSignalOut(
                kind=hs.kind, best_sim=hs.best_sim,
                mean_sim=hs.mean_sim, confidence=hs.confidence,
            )
        return prompt, citations, gaps_referenced, hole_out, ctx.commit_snippets

    def answer(self, req: ChatRequest, *, repo_name: str, commit_sha: str) -> ChatResponse:
        """Non-streaming answer."""
        started = time.time()
        if self._meter is not None:
            self._meter.check_user_budget()  # raises CostCapError → 429
        prompt, citations, gaps_referenced, hole_out, commit_snippets = (
            self._prepare(req, repo_name, commit_sha)
        )
        completion = self._llm.complete(
            [{"role": "user", "content": prompt}],
            system=ACTIVE_SYSTEM_PROMPT,
            max_tokens=1024,
        )
        cost = (
            self._meter.record_llm(completion, repo_id=req.repo_id, operation="chat")
            if self._meter is not None else 0.0
        )
        return ChatResponse(
            repo_id=req.repo_id,
            answer=completion.text,
            citations=citations,
            provider_used=completion.provider,
            model_used=completion.model,
            usage=completion.usage,
            latency_ms=int((time.time() - started) * 1000),
            estimated_cost_usd=cost,
            gaps_referenced=gaps_referenced,
            hole_signal=hole_out,
            commit_snippets=commit_snippets,
        )

    async def stream(
        self, req: ChatRequest, *, repo_name: str, commit_sha: str
    ) -> AsyncIterator[tuple[str, object]]:
        """Yield ("citations", [...]), then ("token", delta)*, then ("done"|"error", ...)."""
        started = time.time()
        if self._meter is not None:
            self._meter.check_user_budget()  # raises CostCapError → surfaced as SSE error/429
        prompt, citations, gaps_referenced, hole_out, commit_snippets = (
            self._prepare(req, repo_name, commit_sha)
        )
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
            yield "error", {
                "message": str(exc),
                "partial": "".join(parts),
                "type": exc.__class__.__name__,
            }
            return

        model_used = getattr(self._llm, "_model", "")
        cost = 0.0
        if self._meter is not None:
            completion = Completion(
                text="".join(parts), model=model_used, provider=self._llm.name, usage=usage
            )
            cost = self._meter.record_llm(completion, repo_id=req.repo_id, operation="chat")
        response = ChatResponse(
            repo_id=req.repo_id,
            answer="".join(parts),
            citations=citations,
            provider_used=self._llm.name,
            model_used=model_used,
            usage=usage,
            latency_ms=int((time.time() - started) * 1000),
            estimated_cost_usd=cost,
            gaps_referenced=gaps_referenced,
            hole_signal=hole_out,
            commit_snippets=commit_snippets,
        )
        yield "done", response
