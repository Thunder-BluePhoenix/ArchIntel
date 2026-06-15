"""Vector retrieval + call-graph expansion (docs/02 §2.2/§2.4, docs/09 §9.4).

Embeds the query, vector-searches the repo collection, optionally expands along the call
graph (callers/callees), re-ranks, then delegates prompt-block assembly + token budgeting
to ContextAssembler. Includes embedding-hole detection (docs/09 §9.3) and prompt-injection
sanitization (docs/14 §14.5) on retrieved chunks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archintel.core.graph.store import GraphStore
from archintel.core.ingestion.history import CommitHistoryStore
from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.reasoning.sanitize import sanitize_chunk_dict
from archintel.core.retrieval.context import (
    DEFAULT_CONTEXT_TOKEN_BUDGET,
    ContextAssembler,
)
from archintel.core.retrieval.expander import GraphExpander
from archintel.core.retrieval.holefinder import HoleSignal, detect_hole
from archintel.core.retrieval.ranker import rank_hits
from archintel.core.store.chroma import ChromaStore

GRAPH_EXPAND_MAX_NODES = 6  # cap on graph-expanded chunks per query (docs/09 §9.6 spirit)
_COMMIT_SEARCH_LIMIT = 6    # max commit messages to surface per query


@dataclass
class RetrievedContext:
    chunks_block: str = ""
    citations: list[Citation] = field(default_factory=list)
    truncated: bool = False
    hole_signal: HoleSignal | None = None   # docs/09 §9.3 — None means retrieval is healthy
    seeds: list[dict] = field(default_factory=list)  # raw seed hits (for hole detection)
    commit_snippets: list[str] = field(default_factory=list)  # matched commit messages


class Retriever:
    """Embed a query, fetch + graph-expand the most relevant chunks for a repo."""

    def __init__(
        self,
        chroma: ChromaStore,
        embedder: EmbeddingProvider,
        graph: GraphStore | None = None,
        token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET,
        *,
        hole_hard_threshold: float = 0.30,
        hole_soft_threshold: float = 0.42,
        hole_flatness_eps: float = 0.05,
        history_store: CommitHistoryStore | None = None,
    ) -> None:
        self._chroma = chroma
        self._embedder = embedder
        self._assembler = ContextAssembler(token_budget)
        self._expander = GraphExpander(graph, chroma) if graph is not None else None
        self._hole_hard = hole_hard_threshold
        self._hole_soft = hole_soft_threshold
        self._hole_eps = hole_flatness_eps
        self._history = history_store

    def retrieve(
        self, repo_id: str, query: str, top_k: int, *, expand_hops: int = 1
    ) -> RetrievedContext:
        """Vector search → sanitize → hole-detect → (optional) graph expansion → assemble."""
        query_vec = self._embedder.embed([query])[0]
        seeds = self._chroma.query(repo_id, query_vec, top_k)
        for hit in seeds:
            hit["via"] = "vector"

        # ── embedding-hole detection (docs/09 §9.3): check BEFORE expansion ──
        hole = detect_hole(
            seeds,
            hard_threshold=self._hole_hard,
            soft_threshold=self._hole_soft,
            flatness_eps=self._hole_eps,
        )

        if self._expander is not None and expand_hops > 0:
            expanded = self._expander.expand(
                repo_id, seeds, hops=expand_hops, max_nodes=GRAPH_EXPAND_MAX_NODES
            )
            hits = rank_hits(seeds, expanded)
        else:
            hits = seeds

        # ── prompt-injection sanitization (docs/14 §14.5) ──
        hits = [sanitize_chunk_dict(h) for h in hits]

        assembled = self._assembler.assemble(hits)

        # ── commit history search (Layer 3 — Historical) ──
        commit_snippets: list[str] = []
        if self._history is not None:
            # Extract meaningful keywords: drop short/common words
            keywords = [w for w in query.split() if len(w) > 3]
            keyword = " ".join(keywords[:4]) if keywords else query[:40]
            records = self._history.search(repo_id, keyword, limit=_COMMIT_SEARCH_LIMIT)
            commit_snippets = [
                f"[{r.sha[:7]}] {r.message} (by {r.author or 'unknown'})"
                for r in records
            ]

        return RetrievedContext(
            chunks_block=assembled.chunks_block,
            citations=assembled.citations,
            truncated=assembled.truncated,
            hole_signal=hole,
            seeds=seeds,
            commit_snippets=commit_snippets,
        )
