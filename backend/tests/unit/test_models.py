"""Unit tests for Pydantic models (docs/04)."""

from __future__ import annotations

from archintel.core.models.chat import ChatRequest, Citation
from archintel.core.models.chunk import Chunk, ChunkType, Language
from archintel.core.models.repo import IndexRequest, RepoState


def test_chunk_defaults_empty_graph_fields():
    c = Chunk(
        chunk_id="c1", repo_id="r1", type=ChunkType.FUNCTION, name="f", file="a.py",
        language=Language.PYTHON, code="def f(): pass", symbol_path="a.f",
        start_line=1, end_line=1, content_hash="h",
    )
    assert c.calls_out == [] and c.called_by == []
    assert c.has_test is False
    assert c.chunk_version == 1


def test_index_request_defaults():
    req = IndexRequest(repo_url="https://github.com/x/y")
    assert req.ref is None and req.force_reindex is False


def test_chat_request_defaults():
    req = ChatRequest(repo_id="r1", message="hi")
    assert req.top_k == 12
    assert req.expand_hops == 1   # call-graph expansion on by default (Phase 3)
    assert req.include_gaps is True
    assert req.stream is False


def test_citation_via_default():
    c = Citation(chunk_id="c1", file="a.py", start_line=1, end_line=2,
                 symbol_path="a.f", score=0.9)
    assert c.via == "vector"


def test_repo_state_values():
    assert RepoState.READY.value == "ready"
    assert RepoState("queued") is RepoState.QUEUED
