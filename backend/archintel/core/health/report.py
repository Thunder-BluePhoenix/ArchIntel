"""Build the full health report (docs/17 §17.5).

Combines the latest stored score + trend with the top gaps dragging each sub-score down
(the "what's pulling this down" links). Draggers come from the gap store by type/family.
"""

from __future__ import annotations

from archintel.core.models.gap import Gap
from archintel.core.models.health import HealthDragger, HealthReport
from archintel.core.store.gapstore import GapStore
from archintel.core.store.healthstore import HealthStore

# Sub-score → the gap filter that explains it (docs/17 §17.5).
_DRAGGER_QUERY: dict[str, dict] = {
    "test_coverage": {"gap_type": "untested"},
    "doc_coverage": {"gap_type": "undocumented"},
    "staleness": {"family": "staleness"},
    "dead_code": {"gap_type": "orphan"},
}
_DRAGGER_LIMIT = 5


def _to_dragger(g: Gap) -> HealthDragger:
    ev = g.evidence[0] if g.evidence else None
    return HealthDragger(
        gap_id=g.gap_id, type=g.type.value, severity=g.severity.value, score=g.score,
        title=g.title,
        file=ev.file if ev else None,
        start_line=ev.start_line if ev else None,
        end_line=ev.end_line if ev else None,
    )


def build_health_report(
    repo_id: str, health_store: HealthStore, gap_store: GapStore
) -> HealthReport:
    """Assemble the latest score + trend + per-sub-score draggers."""
    latest = health_store.latest(repo_id)
    trend = health_store.trend(repo_id)

    draggers: dict[str, list[HealthDragger]] = {}
    for sub, query in _DRAGGER_QUERY.items():
        page = gap_store.query(repo_id, sort="score", limit=_DRAGGER_LIMIT, **query)
        draggers[sub] = [_to_dragger(g) for g in page.gaps]

    if latest is None:
        return HealthReport(repo_id=repo_id, trend=trend, draggers=draggers)
    return HealthReport(
        repo_id=repo_id,
        overall=latest.overall,
        sub_scores=latest.sub_scores,
        computed_at=latest.computed_at,
        commit_sha=latest.commit_sha,
        staleness_confidence=latest.staleness_confidence,
        trend=trend,
        draggers=draggers,
    )
