"""Query-time call-graph expansion (docs/09 §9.4 step ③).

Given the vector-search seed hits, pulls in their call-graph neighbors (callers + callees)
so an answer about a function can include what it calls and what calls it — even when those
neighbors weren't lexically similar to the query. Budgeted by hop depth + node cap; the
expanded hits are tagged `via="graph"` and scored below their seeds (hop decay × edge
confidence × seed similarity).
"""

from __future__ import annotations

from archintel.core.graph.store import GraphStore
from archintel.core.graph.traversal import expand_seeds
from archintel.core.store.chroma import ChromaStore

HOP_DECAY = 0.5  # each hop away from a seed halves the inherited relevance


class GraphExpander:
    """Expand vector seeds along the call graph and fetch the new chunks."""

    def __init__(self, graph: GraphStore, chroma: ChromaStore) -> None:
        self._graph = graph
        self._chroma = chroma

    def expand(
        self,
        repo_id: str,
        seeds: list[dict],
        *,
        hops: int = 1,
        max_nodes: int = 6,
        direction: str = "both",
    ) -> list[dict]:
        """Return graph-expanded hits (same shape as Chroma hits) with `via="graph"`.

        `seeds` are the vector hits ({id, document, metadata, score}). Expanded chunks
        already present in the seed set are skipped.
        """
        if hops <= 0 or not seeds:
            return []
        seed_ids = [h["id"] for h in seeds]
        top_seed_score = max((float(h.get("score", 0.0)) for h in seeds), default=0.5)

        expansions = expand_seeds(
            self._graph, repo_id, seed_ids,
            direction=direction, hops=hops, max_nodes=max_nodes,
        )
        out: list[dict] = []
        for exp in expansions:
            chunk = self._chroma.get_chunk(repo_id, exp.chunk_id)
            if chunk is None:
                continue  # graph node not in the vector store (shouldn't happen; be safe)
            score = top_seed_score * (HOP_DECAY ** exp.hop) * exp.confidence
            out.append(
                {
                    "id": chunk["id"],
                    "document": chunk.get("document", ""),
                    "metadata": chunk.get("metadata", {}),
                    "score": round(score, 4),
                    "via": "graph",
                }
            )
        return out
