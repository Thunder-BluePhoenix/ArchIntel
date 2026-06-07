"""Vector retrieval (docs/02 §2.2, docs/09 §9.4 step ②).

Embeds the query, vector-searches the repo collection, and delegates prompt-block
assembly + token budgeting to ContextAssembler (retrieval/context.py). Graph expansion
and gap injection arrive in Phase 3.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.retrieval.context import (
    DEFAULT_CONTEXT_TOKEN_BUDGET,
    ContextAssembler,
)
from archintel.core.store.chroma import ChromaStore


@dataclass
class RetrievedContext:
    chunks_block: str = ""
    citations: list[Citation] = field(default_factory=list)
    truncated: bool = False


class Retriever:
    """Embed a query and fetch the most relevant chunks for a repo."""

    def __init__(
        self,
        chroma: ChromaStore,
        embedder: EmbeddingProvider,
        token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET,
    ) -> None:
        self._chroma = chroma
        self._embedder = embedder
        self._assembler = ContextAssembler(token_budget)

    def retrieve(self, repo_id: str, query: str, top_k: int) -> RetrievedContext:
        """Return assembled, budgeted context (chunk block + citations) for a query."""
        query_vec = self._embedder.embed([query])[0]
        hits = self._chroma.query(repo_id, query_vec, top_k)
        assembled = self._assembler.assemble(hits)
        return RetrievedContext(
            chunks_block=assembled.chunks_block,
            citations=assembled.citations,
            truncated=assembled.truncated,
        )
