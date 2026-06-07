"""Health-score computation (docs/17 §17.2).

Derives the four sub-scores + overall from the repo's chunks and detected gaps. Null
sub-scores (undefined denominators) are excluded from `overall` via weight renormalization,
so a library with no public API isn't scored "0% documented".
"""

from __future__ import annotations

import time

from archintel.core.models.chunk import Chunk, ChunkType
from archintel.core.models.gap import Gap, GapType
from archintel.core.models.health import HealthScore, SubScores

# Default weights (docs/17 §17.2.2) — must sum to 1.0; renormalized over non-null sub-scores.
W_TEST, W_DOC, W_STALE, W_DEAD = 0.35, 0.25, 0.25, 0.15
_DOC_MIN_CHARS = 10
_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}
_DOCUMENTABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS}


def _nontrivial(doc: str | None) -> bool:
    if not doc:
        return False
    s = doc.strip()
    return len(s) >= _DOC_MIN_CHARS and s.lower() not in {"todo", "tbd", "fixme"}


def compute_health(
    repo_id: str, chunks: list[Chunk], gaps: list[Gap], *, commit_sha: str | None = None
) -> HealthScore:
    """Compute the health score from chunks + gaps (docs/17 §17.2)."""
    total = len(chunks)
    if total == 0:
        return HealthScore(repo_id=repo_id, overall=None, chunk_count=0,
                           exported_count=0, commit_sha=commit_sha,
                           computed_at=int(time.time()))

    exported_callable = [c for c in chunks if c.is_exported and c.type in _CALLABLE]
    exported_documentable = [c for c in chunks if c.is_exported and c.type in _DOCUMENTABLE]

    # ── test coverage ──
    test = (
        100.0 * sum(1 for c in exported_callable if c.has_test) / len(exported_callable)
        if exported_callable else None
    )
    # ── doc coverage ──
    doc = (
        100.0 * sum(1 for c in exported_documentable if _nontrivial(c.docstring))
        / len(exported_documentable)
        if exported_documentable else None
    )
    # ── staleness: severity-weighted via STALE_* gap recency_factor (worst per chunk) ──
    stale_weight: dict[str, float] = {}
    has_ts = any(c.last_modified_ts is not None for c in chunks)
    for g in gaps:
        if g.family.value == "staleness":
            cur = stale_weight.get(g.primary_chunk_id, 0.0)
            stale_weight[g.primary_chunk_id] = max(cur, g.recency_factor)
    staleness = round(100.0 * (1.0 - sum(stale_weight.values()) / total), 2)
    staleness_confidence = "high" if has_ts else "low"

    # ── dead code: fraction of chunks flagged orphan ──
    orphan_chunks = {g.primary_chunk_id for g in gaps if g.type is GapType.ORPHAN}
    dead = round(100.0 * (1.0 - len(orphan_chunks) / total), 2)

    sub = SubScores(
        test_coverage=round(test, 2) if test is not None else None,
        doc_coverage=round(doc, 2) if doc is not None else None,
        staleness=staleness,
        dead_code=dead,
    )
    overall = _weighted_overall(sub)
    return HealthScore(
        repo_id=repo_id,
        overall=overall,
        sub_scores=sub,
        chunk_count=total,
        exported_count=len(exported_documentable),
        staleness_confidence=staleness_confidence,
        commit_sha=commit_sha,
        computed_at=int(time.time()),
    )


def _weighted_overall(sub: SubScores) -> float | None:
    """Weighted blend over non-null sub-scores, with weights renormalized (docs/17 §17.2.3)."""
    pairs = [
        (sub.test_coverage, W_TEST),
        (sub.doc_coverage, W_DOC),
        (sub.staleness, W_STALE),
        (sub.dead_code, W_DEAD),
    ]
    present = [(v, w) for v, w in pairs if v is not None]
    if not present:
        return None
    wsum = sum(w for _, w in present)
    return round(sum(v * w for v, w in present) / wsum, 1)
