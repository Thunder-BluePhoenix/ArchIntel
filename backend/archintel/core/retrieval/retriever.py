"""Vector retrieval + context assembly (docs/02 §2.2, docs/09 §9.4 step ②).

Phase 0: embed the query, vector-search the repo collection, and assemble the retrieved
chunks into a prompt context block with citations. Graph expansion and gap injection
arrive in Phase 3.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.store.chroma import ChromaStore


@dataclass
class RetrievedContext:
    chunks_block: str = ""
    citations: list[Citation] = field(default_factory=list)


class Retriever:
    """Embed a query and fetch the most relevant chunks for a repo."""

    def __init__(self, chroma: ChromaStore, embedder: EmbeddingProvider) -> None:
        self._chroma = chroma
        self._embedder = embedder

    def retrieve(self, repo_id: str, query: str, top_k: int) -> RetrievedContext:
        """Return assembled context (chunk block + citations) for a query."""
        query_vec = self._embedder.embed([query])[0]
        hits = self._chroma.query(repo_id, query_vec, top_k)
        return self._assemble(hits)

    @staticmethod
    def _assemble(hits: list[dict]) -> RetrievedContext:
        """Render hits into the CHAT_PROMPT chunk block + Citation list (docs/25 §4.1)."""
        blocks: list[str] = []
        citations: list[Citation] = []
        for hit in hits:
            meta = hit.get("metadata", {}) or {}
            cid = hit["id"]
            path = meta.get("path", "")
            symbol_path = meta.get("symbol_path", path)
            start = int(meta.get("start_line", 0) or 0)
            end = int(meta.get("end_line", 0) or 0)
            ctype = meta.get("type", "module")
            language = meta.get("language", "")
            score = float(hit.get("score", 0.0))
            header = (
                f"[chunk:{cid}] {symbol_path}  ·  {ctype}  ·  {path}:{start}-{end}  ·  via=vector"
            )
            fence_lang = _fence_language(language)
            blocks.append(f"{header}\n```{fence_lang}\n{hit.get('document', '')}\n```")
            citations.append(
                Citation(
                    chunk_id=cid,
                    file=path,
                    start_line=start,
                    end_line=end,
                    symbol_path=symbol_path,
                    score=round(score, 4),
                    via="vector",
                )
            )
        return RetrievedContext(chunks_block="\n\n".join(blocks), citations=citations)


def _fence_language(language: str) -> str:
    """Map a Language value to a markdown fence hint."""
    return {
        "python": "python",
        "javascript": "javascript",
        "typescript": "typescript",
        "tsx": "tsx",
        "jsx": "jsx",
        "markdown": "markdown",
    }.get(language, "")


# Re-exported for callers that want the raw decode of list metadata.
def decode_list_meta(meta: dict, key: str) -> list:
    """Decode a JSON-encoded list metadata field (docs/04 §4.8)."""
    raw = meta.get(key)
    if not raw:
        return []
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return []
