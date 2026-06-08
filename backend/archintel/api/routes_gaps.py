"""GET /repo-gaps/{repo_id} — ranked, filtered negative-retrieval findings (docs/05 §5.5)."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.gap import GapsResponse
from archintel.deps import get_engine

router = APIRouter()

GAP_FRESH_DAYS = 7  # docs/09 §9.5.1


@router.get("/repo-gaps/{repo_id}", response_model=GapsResponse)
def repo_gaps(
    repo_id: str,
    family: str | None = Query(None, description="coverage|consistency|staleness"),
    type: str | None = Query(None, description="specific GapType"),
    severity: str | None = Query(None, description="minimum severity"),
    path: str | None = Query(None, description="filter to a file/dir prefix"),
    chunk_id: str | None = Query(None, description="filter to gaps on a single chunk"),
    sort: str = Query("score", description="score|severity|recency"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    engine: ArchIntelEngine = Depends(get_engine),
) -> GapsResponse:
    """Return ranked gaps with freshness metadata (raises 404/409 via handlers)."""
    page = engine.gaps(
        repo_id, family=family, gap_type=type, min_severity=severity,
        path_prefix=path, chunk_id=chunk_id, sort=sort, limit=limit, offset=offset,
    )
    # freshness (docs/09 §9.5): stale if gaps were computed > GAP_FRESH_DAYS ago.
    age_days: int | None = None
    stale = False
    note: str | None = None
    if page.computed_at:
        age_days = int((time.time() - page.computed_at) // 86400)
        if age_days >= GAP_FRESH_DAYS:
            stale = True
            note = (f"Gaps were computed {age_days} days ago against "
                    f"{page.commit_sha or 'unknown'}; re-index to refresh.")
    return GapsResponse(
        repo_id=repo_id,
        total=page.total,
        counts_by_family=page.counts_by_family,
        counts_by_severity=page.counts_by_severity,
        gaps=page.gaps,
        gaps_computed_at=page.computed_at,
        gaps_commit_sha=page.commit_sha,
        index_age_days=age_days,
        stale=stale,
        freshness_note=note,
    )
