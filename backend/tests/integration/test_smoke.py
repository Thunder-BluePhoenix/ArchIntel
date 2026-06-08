"""Phase 0 end-to-end smoke test (exit criterion, docs/07 Phase 0).

Indexes a tiny local repo through the real pipeline (clone-local → discover → chunk →
embed → store), then runs the full chat path with a fake LLM. Asserts READY, chunk
counts, idempotent reuse, retrieval grounding, and the FastAPI surface.
"""

from __future__ import annotations

import pytest

from archintel.core.engine import ArchIntelEngine, RepoNotReadyError
from archintel.core.models.chat import ChatRequest
from archintel.core.models.repo import RepoState


def test_index_then_chat_end_to_end(engine: ArchIntelEngine, sample_repo):
    # ── index ──
    record = engine.index(str(sample_repo))
    assert record.state is RepoState.READY
    assert record.chunk_count > 0
    assert "python" in record.languages

    # status reaches READY
    status = engine.status(record.repo_id)
    assert status.state is RepoState.READY
    assert status.progress == 1.0
    assert status.chunk_count == record.chunk_count

    # ── chat returns a grounded answer with citations ──
    resp = engine.chat(ChatRequest(repo_id=record.repo_id, message="How does routing work?"))
    assert resp.answer
    assert resp.citations, "expected at least one citation"
    assert resp.provider_used == "fake"
    # the cited chunk should be a real chunk from the repo
    assert all(c.file for c in resp.citations)


def test_list_indexed_returns_repo(engine: ArchIntelEngine, sample_repo):
    """Backs GET /repos (used by the CLI api-mode resolver)."""
    rec = engine.index(str(sample_repo))
    assert any(r.repo_id == rec.repo_id for r in engine.list_indexed())


def test_index_is_idempotent_reuse(engine: ArchIntelEngine, sample_repo):
    first = engine.index(str(sample_repo))
    # second call returns the existing READY record without re-running the pipeline
    second = engine.index(str(sample_repo))
    assert second.repo_id == first.repo_id
    assert second.state is RepoState.READY
    assert second.indexed_at == first.indexed_at  # not re-indexed


def test_chat_before_index_raises_not_ready(engine: ArchIntelEngine):
    with pytest.raises(Exception) as exc_info:
        engine.chat(ChatRequest(repo_id="nonexistent", message="hi"))
    # unknown repo → RepoNotFoundError (subclass check)
    from archintel.core.engine import RepoNotFoundError
    assert isinstance(exc_info.value, (RepoNotFoundError, RepoNotReadyError))


@pytest.mark.asyncio
async def test_chat_streaming_path(engine: ArchIntelEngine, sample_repo):
    record = engine.index(str(sample_repo))
    events = []
    async for event, _payload in engine.chat_stream(
        ChatRequest(repo_id=record.repo_id, message="auth", stream=True)
    ):
        events.append(event)
    assert events[0] == "citations"
    assert "token" in events
    assert events[-1] == "done"


def test_retrieval_is_lexically_relevant(engine: ArchIntelEngine, sample_repo):
    record = engine.index(str(sample_repo))
    # a query about auth should retrieve the auth file among its citations
    resp = engine.chat(ChatRequest(repo_id=record.repo_id, message="verify token auth user"))
    files = {c.file for c in resp.citations}
    assert any("auth" in f for f in files)


def test_healthz_via_fastapi(engine: ArchIntelEngine, monkeypatch):
    """The /healthz endpoint returns ok with the engine's stores reachable."""
    from fastapi.testclient import TestClient

    import archintel.deps as deps
    from archintel.main import create_app

    # point the app's singleton engine at our temp-configured engine
    monkeypatch.setattr(deps, "get_engine", lambda: engine)
    # also patch the reference imported into route modules
    import archintel.api.routes_health as rh
    monkeypatch.setattr(rh, "get_engine", lambda: engine)

    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/api/v1/healthz")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] in {"ok", "degraded"}
        assert body["providers"]["embedder"].startswith("hash-bow")
