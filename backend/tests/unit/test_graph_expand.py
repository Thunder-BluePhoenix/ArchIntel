"""Unit tests for graph traversal + query-time expansion (docs/02 §2.4, docs/09 §9.4)."""

from __future__ import annotations

from archintel.core.graph.traversal import expand_seeds
from archintel.core.retrieval.ranker import rank_hits


class _FakeGraph:
    """Minimal GraphStore stand-in: adjacency dict {chunk_id: [(neighbor, conf)]}."""

    def __init__(self, out_edges: dict[str, list[tuple[str, float]]]):
        self._out = out_edges
        self._in: dict[str, list[tuple[str, float]]] = {}
        for src, tgts in out_edges.items():
            for t, c in tgts:
                self._in.setdefault(t, []).append((src, c))

    def neighbors(self, repo_id, chunk_id, direction="both"):
        from archintel.core.graph.store import Neighbor

        rows: list[tuple[str, float]] = []
        if direction in ("out", "both"):
            rows += self._out.get(chunk_id, [])
        if direction in ("in", "both"):
            rows += self._in.get(chunk_id, [])
        return [Neighbor(cid, conf, "call") for cid, conf in rows]


def test_expand_one_hop_both_directions():
    # a -> b -> c ; d -> a
    g = _FakeGraph({"a": [("b", 0.9)], "b": [("c", 0.8)], "d": [("a", 0.7)]})
    out = expand_seeds(g, "r", ["a"], hops=1, max_nodes=10)
    ids = {e.chunk_id for e in out}
    assert ids == {"b", "d"}  # callee b + caller d; not c (2 hops)


def test_expand_respects_hops_and_excludes_seeds():
    g = _FakeGraph({"a": [("b", 0.9)], "b": [("c", 0.8)]})
    out = expand_seeds(g, "r", ["a"], direction="out", hops=2, max_nodes=10)
    ids = {e.chunk_id for e in out}
    assert ids == {"b", "c"}
    assert all(e.chunk_id != "a" for e in out)  # seed excluded
    assert next(e for e in out if e.chunk_id == "b").hop == 1
    assert next(e for e in out if e.chunk_id == "c").hop == 2


def test_expand_node_cap():
    g = _FakeGraph({"a": [("b", 0.9), ("c", 0.8), ("d", 0.7), ("e", 0.6)]})
    out = expand_seeds(g, "r", ["a"], direction="out", hops=1, max_nodes=2)
    assert len(out) == 2
    # highest-confidence neighbors kept first
    assert {e.chunk_id for e in out} == {"b", "c"}


def test_ranker_dedupes_vector_wins():
    seeds = [{"id": "x", "score": 0.5, "via": "vector"}]
    expanded = [
        {"id": "x", "score": 0.9, "via": "graph"},
        {"id": "y", "score": 0.3, "via": "graph"},
    ]
    ranked = rank_hits(seeds, expanded)
    by_id = {h["id"]: h for h in ranked}
    assert by_id["x"]["via"] == "vector"  # vector seed preserved despite lower score
    assert by_id["y"]["via"] == "graph"
    assert [h["id"] for h in ranked] == ["x", "y"]  # sorted by score desc
