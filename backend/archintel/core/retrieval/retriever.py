"""Vector retrieval + call-graph expansion (docs/02 §2.2/§2.4, docs/09 §9.4).

Embeds the query, vector-searches the repo collection, optionally expands along the call
graph (callers/callees), re-ranks, then delegates prompt-block assembly + token budgeting
to ContextAssembler. Gap injection arrives in Phase 3D.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archintel.core.graph.store import GraphStore
from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.retrieval.context import (
    DEFAULT_CONTEXT_TOKEN_BUDGET,
    ContextAssembler,
)
from archintel.core.retrieval.expander import GraphExpander
from archintel.core.retrieval.ranker import rank_hits
from archintel.core.store.chroma import ChromaStore

GRAPH_EXPAND_MAX_NODES = 6  # cap on graph-expanded chunks per query (docs/09 §9.6 spirit)


@dataclass
class RetrievedContext:
    chunks_block: str = ""
    citations: list[Citation] = field(default_factory=list)
    truncated: bool = False


class Retriever:
    """Embed a query, fetch + graph-expand the most relevant chunks for a repo."""

    def __init__(
        self,
        chroma: ChromaStore,
        embedder: EmbeddingProvider,
        graph: GraphStore | None = None,
        token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET,
    ) -> None:
        self._chroma = chroma
        self._embedder = embedder
        self._assembler = ContextAssembler(token_budget)
        self._expander = GraphExpander(graph, chroma) if graph is not None else None

    def retrieve(
        self, repo_id: str, query: str, top_k: int, *, expand_hops: int = 1
    ) -> RetrievedContext:
        """Vector search → (optional) graph expansion → rank → budgeted assembly."""
        query_vec = self._embedder.embed([query])[0]
        seeds = self._chroma.query(repo_id, query_vec, top_k)
        for hit in seeds:
            hit["via"] = "vector"

        if self._expander is not None and expand_hops > 0:
            expanded = self._expander.expand(
                repo_id, seeds, hops=expand_hops, max_nodes=GRAPH_EXPAND_MAX_NODES
            )
            hits = rank_hits(seeds, expanded)
        else:
            hits = seeds

        assembled = self._assembler.assemble(hits)
        return RetrievedContext(
            chunks_block=assembled.chunks_block,
            citations=assembled.citations,
            truncated=assembled.truncated,
        )
