"""Fan-out retrieval across a group's member repos (docs/13 §13.3).

Queries each member collection with the same embedding, then merges with a per-repo
dominance penalty (down-weight a repo's lower-ranked hits) so one large repo can't crowd
out the others. Citations are tagged with repo_id/repo_name for provenance.
"""

from __future__ import annotations

from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.retrieval.context import render_block
from archintel.core.store.chroma import ChromaStore

DOMINANCE_PENALTY = 0.04   # subtracted per within-repo rank
PER_REPO_CAP = 5


def fanout_retrieve(
    chroma: ChromaStore,
    embedder: EmbeddingProvider,
    members: list[tuple[str, str]],   # (repo_id, repo_name)
    query: str,
    top_k: int,
    *,
    per_repo_cap: int = PER_REPO_CAP,
    penalty: float = DOMINANCE_PENALTY,
) -> tuple[str, list[Citation]]:
    qv = embedder.embed([query])[0]
    hits: list[dict] = []
    for repo_id, repo_name in members:
        for rank, h in enumerate(chroma.query(repo_id, qv, top_k)):
            h["repo_id"] = repo_id
            h["repo_name"] = repo_name
            h["adj_score"] = float(h.get("score", 0.0)) - penalty * rank
            hits.append(h)
    hits.sort(key=lambda h: -h["adj_score"])

    selected: list[dict] = []
    per: dict[str, int] = {}
    for h in hits:
        if per.get(h["repo_id"], 0) >= per_repo_cap:
            continue
        selected.append(h)
        per[h["repo_id"]] = per.get(h["repo_id"], 0) + 1
        if len(selected) >= top_k:
            break

    blocks: list[str] = []
    citations: list[Citation] = []
    for h in selected:
        block, cite = render_block(h)
        cite = cite.model_copy(update={"repo_id": h["repo_id"], "repo_name": h["repo_name"]})
        # prefix the block header with the repo so the LLM can attribute cross-repo claims
        blocks.append(f"# repo: {h['repo_name']}\n{block}")
        citations.append(cite)
    return "\n\n".join(blocks), citations
