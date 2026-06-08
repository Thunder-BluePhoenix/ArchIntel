"""Integration tests: multi-repo groups + NL graph query (docs/13, docs/19, Phase 10)."""

from __future__ import annotations

from pathlib import Path

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.chat import ChatRequest


def _make_repo(root: Path, name: str, content: str) -> Path:
    d = root / name
    d.mkdir()
    (d / "service.py").write_text(content)
    return d


def test_group_fanout_chat_and_cross_edges(engine: ArchIntelEngine, tmp_path: Path):
    # two "services" that share a symbol name `process_order` (a shared contract)
    a = _make_repo(tmp_path, "svc_a", "def process_order(o):\n    return charge(o)\n")
    b = _make_repo(tmp_path, "svc_b", "def process_order(o):\n    return ship(o)\n")
    rec_a = engine.index(str(a))
    rec_b = engine.index(str(b))

    group = engine.create_group("orders", [rec_a.repo_id, rec_b.repo_id])
    assert len(group.member_repo_ids) == 2

    # fan-out chat → citations from BOTH repos (provenance-tagged)
    resp = engine.chat(
        ChatRequest(repo_group_id=group.group_id, message="how is an order processed")
    )
    assert resp.answer
    repos_cited = {c.repo_id for c in resp.citations if c.repo_id}
    assert len(repos_cited) >= 2  # answer drew from ≥2 repos

    # cross-repo edge: shared symbol `process_order`
    gg = engine.group_graph(group.group_id)
    assert any(e.kind == "shared_symbol" and "process_order" in e.evidence
               for e in gg.cross_repo_edges)
    assert len(gg.repos) == 2

    # group gaps roll up per repo
    gaps = engine.group_gaps(group.group_id)
    assert len(gaps.per_repo) == 2


def test_member_repo_still_works_standalone(engine: ArchIntelEngine, tmp_path: Path):
    """Non-breaking overlay: a grouped repo still answers as a single-repo index (docs/13 §13.6)."""
    a = _make_repo(tmp_path, "solo", "def handler():\n    return 1\n")
    rec = engine.index(str(a))
    engine.create_group("g", [rec.repo_id])
    single = engine.chat(ChatRequest(repo_id=rec.repo_id, message="what does handler do"))
    assert single.answer and single.repo_id == rec.repo_id


def test_graph_query_dependency(engine: ArchIntelEngine, tmp_path: Path):
    code = (
        "def helper():\n    return 1\n\n\n"
        "def caller():\n    return helper()\n"
    )
    d = _make_repo(tmp_path, "gq", code)
    rec = engine.index(str(d))
    result = engine.graph_query(rec.repo_id, "what depends on helper?")
    assert result.interpretation.intent == "DEPENDENCY"
    assert result.interpretation.direction == "in"
    assert result.slice is not None
