"""N-hop call-graph traversal (docs/02 §2.4, docs/06 §6.4).

Breadth-first expansion from seed chunks over the persisted graph, budgeted by hop depth
and a node cap. Returns expanded chunk ids with the edge confidence and hop distance that
reached them (used to rank/score graph-expanded context, docs/09 §9.4 step ③).
"""

from __future__ import annotations

from dataclasses import dataclass

from archintel.core.graph.store import GraphStore


@dataclass
class Expansion:
    chunk_id: str
    confidence: float  # confidence of the edge that reached this node
    hop: int           # 1 = direct neighbor of a seed


def expand_seeds(
    graph: GraphStore,
    repo_id: str,
    seed_ids: list[str],
    *,
    direction: str = "both",
    hops: int = 1,
    max_nodes: int = 6,
) -> list[Expansion]:
    """BFS from `seed_ids` up to `hops`, returning at most `max_nodes` new chunks.

    Seeds themselves are excluded from the result. Each returned node carries the best
    (highest) edge confidence that reached it and its hop distance. Deterministic order:
    by hop, then confidence desc.
    """
    if hops <= 0 or max_nodes <= 0 or not seed_ids:
        return []

    seeds = set(seed_ids)
    best: dict[str, Expansion] = {}
    frontier = list(seed_ids)
    visited = set(seed_ids)

    for hop in range(1, hops + 1):
        next_frontier: list[str] = []
        for node in frontier:
            for nb in graph.neighbors(repo_id, node, direction):
                if nb.chunk_id in seeds:
                    continue
                existing = best.get(nb.chunk_id)
                if existing is None or nb.confidence > existing.confidence:
                    best[nb.chunk_id] = Expansion(nb.chunk_id, nb.confidence, hop)
                if nb.chunk_id not in visited:
                    visited.add(nb.chunk_id)
                    next_frontier.append(nb.chunk_id)
        frontier = next_frontier
        if not frontier:
            break

    ranked = sorted(best.values(), key=lambda e: (e.hop, -e.confidence, e.chunk_id))
    return ranked[:max_nodes]
