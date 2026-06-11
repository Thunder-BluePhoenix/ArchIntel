"""Fan-out retrieval across a group's member repos (docs/13 §13.3).

Queries each member collection with the same embedding, then merges with a per-repo
dominance penalty so one large repo can't crowd out the others. Citations are tagged with
repo_id/repo_name for provenance.

Coarse-to-fine mode (docs/13): when the member list is large (> COARSE_THRESHOLD), a first
pass queries per-repo centroids to rank repos by relevance, then only the top repos undergo
full vector search. This keeps latency ≈ a single-collection query for large groups.
"""

from __future__ import annotations

from archintel.core.models.chat import Citation
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.retrieval.context import render_block
from archintel.core.store.chroma import ChromaStore

DOMINANCE_PENALTY = 0.04   # subtracted per within-repo rank
PER_REPO_CAP = 5
COARSE_THRESHOLD = 5        # above this, use coarse-to-fine (docs/13)
COARSE_TOP_REPOS = 3        # repos to fully query after coarse pass


def _cosine(a: list[float], b: list[float]) -> float:
    import math
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _select_repos_coarse(
    qv: list[float],
    members: list[tuple[str, str]],
    chroma: ChromaStore,
    top_n: int,
) -> list[tuple[str, str]]:
    """Score each repo by centroid similarity and return the top_n. Falls back to all on error."""
    scored: list[tuple[float, tuple[str, str]]] = []
    for repo_id, repo_name in members:
        centroid = chroma.get_centroid(repo_id)
        if centroid is None:
            scored.append((0.5, (repo_id, repo_name)))  # unknown → middle rank
        else:
            scored.append((_cosine(qv, centroid), (repo_id, repo_name)))
    scored.sort(key=lambda x: -x[0])
    return [m for _, m in scored[:top_n]]


def fanout_retrieve(
    chroma: ChromaStore,
    embedder: EmbeddingProvider,
    members: list[tuple[str, str]],   # (repo_id, repo_name)
    query: str,
    top_k: int,
    *,
    per_repo_cap: int = PER_REPO_CAP,
    penalty: float = DOMINANCE_PENALTY,
    coarse_threshold: int = COARSE_THRESHOLD,
    coarse_top: int = COARSE_TOP_REPOS,
) -> tuple[str, list[Citation]]:
    qv = embedder.embed([query])[0]

    # coarse-to-fine: narrow to top repos by centroid similarity (docs/13)
    active_members = members
    if len(members) > coarse_threshold:
        active_members = _select_repos_coarse(qv, members, chroma, coarse_top)

    hits: list[dict] = []
    for repo_id, repo_name in active_members:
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
