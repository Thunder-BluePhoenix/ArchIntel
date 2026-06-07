"""Call-graph builder (docs/06 §6.4 Phase D).

Resolves every chunk's `raw_call_sites` into edges, then fills the derived fields on the
chunk objects in place: `calls_out`, `called_by`, `has_test`, degrees, and a normalized
degree `centrality`. Returns the nodes + edges to persist in the graph store. Mutating the
chunks here means the edge metadata is carried into ChromaDB at embed/store time, while the
authoritative graph lives in SQLite (docs/02 §2.6).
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

    # ── degrees + normalized centrality (returned separately, not stuffed on the model) ──
    max_degree = max(
        (len(c.calls_out) + len(c.called_by) for c in chunks), default=0
    ) or 1
    metrics: dict[str, NodeMetrics] = {}
    for chunk in chunks:
        in_deg = len(chunk.called_by)
        out_deg = len(chunk.calls_out)
        metrics[chunk.chunk_id] = NodeMetrics(
            in_degree=in_deg,
            out_degree=out_deg,
            centrality=round((in_deg + out_deg) / max_degree, 4),
        )

    return GraphData(nodes=chunks, edges=edges, metrics=metrics)
