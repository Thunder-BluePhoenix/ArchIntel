"""Unit tests for the streaming `error` event (docs/05 §5.3, docs/26 §3e)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

import pytest

from archintel.core.models.chat import ChatRequest
from archintel.core.models.provider import CompletionChunk, ProviderCapabilities
from archintel.core.providers.base import RetryableProviderError
from archintel.core.reasoning.chat import ChatOrchestrator
from archintel.core.retrieval.retriever import RetrievedContext


class _StubRetriever:
    """Returns a fixed context without touching Chroma/embeddings."""

    def retrieve(
        self, repo_id: str, query: str, top_k: int, *, expand_hops: int = 1
    ) -> RetrievedContext:
        from archintel.core.models.chat import Citation

        block = "[chunk:c1] app.f · function · app/f.py:1-3 · via=vector\n```\ndef f(): ...\n```"
        return RetrievedContext(
            chunks_block=block,
            citations=[Citation(chunk_id="c1", file="app/f.py", start_line=1, end_line=3,
                                symbol_path="app.f", score=0.9)],
        )


class _MidStreamFailLLM:
    """Yields one token, then raises — simulating a provider drop (docs/26 §3e)."""

    name = "boom"
    _model = "boom-1"

    def complete(self, *a, **k):  # pragma: no cover - not used here
        raise NotImplementedError

    async def stream(
        self, messages: Sequence[dict[str, str]], *, model=None,
        temperature=0.2, max_tokens=1024, system=None,
    ) -> AsyncIterator[CompletionChunk]:
        yield CompletionChunk(delta="partial ", done=False)
        raise RetryableProviderError("provider dropped mid-stream")

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, context_window=8000, max_output_tokens=512)


@pytest.mark.asyncio
async def test_stream_emits_error_event_on_midstream_failure():
    orch = ChatOrchestrator(_StubRetriever(), _MidStreamFailLLM())
    events = []
    async for event, payload in orch.stream(
        ChatRequest(repo_id="r1", message="q", stream=True),
        repo_name="o/r", commit_sha="abc",
    ):
        events.append((event, payload))

    kinds = [e for e, _ in events]
    assert kinds[0] == "citations"
    assert "token" in kinds
    assert kinds[-1] == "error"  # terminal error, not "done"
    assert "done" not in kinds

    err = events[-1][1]
    assert err["partial"] == "partial "  # partial answer preserved
    assert "dropped" in err["message"]
    assert err["type"] == "RetryableProviderError"
