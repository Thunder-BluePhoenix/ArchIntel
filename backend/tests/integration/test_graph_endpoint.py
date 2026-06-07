"""Integration test for the graph export (GET /repo-graph via engine.graph_slice)."""

from __future__ import annotations

import pytest

from archintel.core.engine import ArchIntelEngine
from archintel.core.graph.slice import GraphFocusNotFound


def test_module_level_graph(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    sl = engine.graph_slice(rec.repo_id, level="module")
    assert sl.level == "module"
    assert sl.nodes, "expected module nodes"
    # module nodes are file paths
    assert all(n.type == "module" for n in sl.nodes)
    assert sl.stats["node_count"] == len(sl.nodes)


def test_symbol_level_whole_graph(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    sl = engine.graph_slice(rec.repo_id, level="symbol")
    assert sl.level == "symbol"
    assert any(n.type in {"function", "method"} for n in sl.nodes)


def test_focused_subgraph(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    # sample repo has app/routing.py with dispatch_request → match_route
    sl = engine.graph_slice(
        rec.repo_id, level="symbol", focus="dispatch_request", depth=1, direction="out"
    )
    assert sl.focus == "dispatch_request"
    symbols = {n.name for n in sl.nodes}
    assert "dispatch_request" in symbols


def test_unknown_focus_raises(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    with pytest.raises(GraphFocusNotFound):
        engine.graph_slice(rec.repo_id, level="symbol", focus="does_not_exist_xyz")


def test_max_nodes_truncates(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    sl = engine.graph_slice(rec.repo_id, level="symbol", max_nodes=2)
    assert len(sl.nodes) <= 2
    assert sl.truncated is True
