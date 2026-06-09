"""Integration tests for the SynapseOS MemoryModule adapter (docs/22, Phase 8)."""

from __future__ import annotations

from pathlib import Path

import pytest

from archintel.core.engine import ArchIntelEngine, RepoNotFoundError
from archintel.core.synapseos.adapter import MemoryModule


def _repo(root: Path) -> Path:
    d = root / "svc"
    d.mkdir()
    (d / "auth.py").write_text(
        '"""Auth module."""\n\n'
        "def verify_token(token):\n"
        '    """Verify a token and return the user."""\n'
        "    return lookup_user(token)\n\n\n"
        "def lookup_user(token):\n"
        "    return {'id': 1}\n"
    )
    return d


def test_recall_returns_structured_payload(engine: ArchIntelEngine, tmp_path):
    mem = MemoryModule(settings=engine.settings)
    # share the engine's stores by pointing at the same paths (the fixture engine + a fresh
    # adapter both use settings → same sqlite/chroma dirs)
    repo_id = mem.index(str(_repo(tmp_path)))
    recall = mem.recall(repo_id, "how does token verification work?")
    assert recall.repo_id == repo_id
    assert recall.query_intent in ("factual", "relational", "gap_shaped")
    assert recall.chunks  # reconstructed Chunk objects (not prose)
    assert all(c.symbol_path for c in recall.chunks)
    assert recall.citations
    assert recall.graph_slice is not None


def test_recall_gaps_and_graph(engine: ArchIntelEngine, tmp_path):
    mem = MemoryModule(settings=engine.settings)
    repo_id = mem.index(str(_repo(tmp_path)))
    gaps = mem.recall_gaps(repo_id)
    assert isinstance(gaps, list)
    sl = mem.recall_graph(repo_id)
    assert sl.repo_id == repo_id


def test_check_before_write(engine: ArchIntelEngine, tmp_path):
    mem = MemoryModule(settings=engine.settings)
    repo_id = mem.index(str(_repo(tmp_path)))
    report = mem.check_before_write(repo_id, "add a function to verify_token a session")
    assert report.suggested_symbol_path
    assert "functions" in report.naming_conventions  # inferred from the repo
    # `verify_token` already exists → flagged as a potential conflict
    assert any("verify_token" in c for c in report.potential_conflicts)


def test_episodic_memory_roundtrip(engine: ArchIntelEngine, tmp_path):
    mem = MemoryModule(settings=engine.settings)
    repo_id = mem.index(str(_repo(tmp_path)))
    mem.remember(repo_id, "s1", "how does token verification work?",
                 "It uses verify_token.", ["c1"])
    # same lexical neighborhood → the local (lexical) embedder retrieves the prior episode
    recall = mem.recall(repo_id, "how does token verification work in detail?")
    assert any("verify_token" in e.answer for e in recall.episodes)


def test_forget_purges_repo(engine: ArchIntelEngine, tmp_path):
    mem = MemoryModule(settings=engine.settings)
    repo_id = mem.index(str(_repo(tmp_path)))
    assert any(r.repo_id == repo_id for r in mem.list_indexed())
    mem.forget(repo_id)
    assert not any(r.repo_id == repo_id for r in mem.list_indexed())
    with pytest.raises(RepoNotFoundError):
        mem.status(repo_id)


def test_adapter_imports_no_framework():
    """Layering: the adapter module imports only core (no api/jobs/fastapi)."""
    import archintel.core.synapseos.adapter as mod

    src = Path(mod.__file__).read_text()
    for forbidden in ("archintel.api", "archintel.jobs", "fastapi", "starlette"):
        assert forbidden not in src
