"""Call-graph builder (docs/06 §6.4 Phase D).

Resolves every chunk's `raw_call_sites` into edges, then fills the derived fields on the
chunk objects in place: `calls_out`, `called_by`, `has_test`, degrees, and PageRank
centrality (docs/06 §6.4, docs/04 §4.5 — "degree (Phase 3), upgradeable to PageRank").
Returns the nodes + edges to persist in the graph store. Mutating the chunks here means the
edge metadata is carried into ChromaDB at embed/store time, while the authoritative graph
lives in SQLite (docs/02 §2.6).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from archintel.core.graph.resolver import resolve_call
from archintel.core.graph.symbols import SymbolIndex, short_name
from archintel.core.models.chunk import Chunk, ChunkType

_TEST_NAME_RE = re.compile(r"^test_(?P<target>.+)$")


@dataclass
class Edge:
    source_id: str
    target_id: str
    kind: str = "call"
    confidence: float = 1.0
    external: bool = False
    weight: int = 1


@dataclass
class NodeMetrics:
    in_degree: int
    out_degree: int
    centrality: float


@dataclass
class GraphData:
    nodes: list[Chunk]
    edges: list[Edge]
    metrics: dict[str, NodeMetrics]  # chunk_id → degree/centrality (kept off the model)


def build_call_graph(chunks: list[Chunk]) -> GraphData:
    """Resolve calls → edges and fill derived graph fields on the chunks. Idempotent."""
    index = SymbolIndex.build(chunks)
    edges: list[Edge] = []

    # ── resolve out-edges ──
    for caller in chunks:
        resolved: dict[str, Edge] = {}  # target_id → edge (dedupe multiple call sites)
        for call in caller.raw_call_sites:
            res = resolve_call(call, caller, index)
            if res is None:
                continue
            existing = resolved.get(res.target_id)
            if existing is None:
                resolved[res.target_id] = Edge(
                    source_id=caller.chunk_id,
                    target_id=res.target_id,
                    kind=res.kind,
                    confidence=res.confidence,
                )
            else:
                existing.weight += 1
                existing.confidence = max(existing.confidence, res.confidence)
        caller.calls_out = list(resolved.keys())
        edges.extend(resolved.values())

    # ── reverse edges (called_by) ──
    called_by: dict[str, list[str]] = {c.chunk_id: [] for c in chunks}
    for edge in edges:
        called_by[edge.target_id].append(edge.source_id)
    for chunk in chunks:
        chunk.called_by = called_by[chunk.chunk_id]

    # ── has_test: edge-based (a TEST chunk calls it) + name-convention backup ──
    test_ids = {c.chunk_id for c in chunks if c.type is ChunkType.TEST}
    tested_by_name: set[str] = set()
    for c in chunks:
        if c.type is ChunkType.TEST:
            m = _TEST_NAME_RE.match(short_name(c.symbol_path))
            if m:
                tested_by_name.add(m.group("target"))
    for chunk in chunks:
        edge_tested = any(src in test_ids for src in chunk.called_by)
        name_tested = short_name(chunk.symbol_path) in tested_by_name
        chunk.has_test = edge_tested or name_tested

    # ── degrees ──
    in_deg_map = {c.chunk_id: len(c.called_by) for c in chunks}
    out_deg_map = {c.chunk_id: len(c.calls_out) for c in chunks}

    # ── PageRank centrality (docs/06 §6.4 — upgradeable from degree) ──
    pr = _pagerank([c.chunk_id for c in chunks], edges)

    metrics: dict[str, NodeMetrics] = {
        c.chunk_id: NodeMetrics(
            in_degree=in_deg_map[c.chunk_id],
            out_degree=out_deg_map[c.chunk_id],
            centrality=pr[c.chunk_id],
        )
        for c in chunks
    }

    return GraphData(nodes=chunks, edges=edges, metrics=metrics)


def _pagerank(
    node_ids: list[str],
    edges: list[Edge],
    *,
    damping: float = 0.85,
    iters: int = 30,
) -> dict[str, float]:
    """Power-iteration PageRank, normalized to 0..1. O(iters × edges), no external deps."""
    n = len(node_ids)
    if n == 0:
        return {}
    node_set = set(node_ids)
    pr: dict[str, float] = {nid: 1.0 / n for nid in node_ids}

    # Build reverse adjacency (in-links) and out-count for internal nodes only.
    out_count: dict[str, int] = {nid: 0 for nid in node_ids}
    in_adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for e in edges:
        if e.source_id in node_set and e.target_id in node_set:
            out_count[e.source_id] += 1
            in_adj[e.target_id].append(e.source_id)

    teleport = (1.0 - damping) / n
    for _ in range(iters):
        new_pr: dict[str, float] = {}
        for nid in node_ids:
            rank_sum = sum(
                pr[src] / max(out_count[src], 1) for src in in_adj[nid]
            )
            new_pr[nid] = teleport + damping * rank_sum
        pr = new_pr

    max_pr = max(pr.values(), default=1.0) or 1.0
    return {nid: round(v / max_pr, 4) for nid, v in pr.items()}
