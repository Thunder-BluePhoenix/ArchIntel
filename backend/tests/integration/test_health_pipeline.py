"""Integration test: indexing records a health score; engine serves the report."""

from __future__ import annotations

from archintel.core.engine import ArchIntelEngine


def test_index_records_health_report(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    report = engine.health_report(rec.repo_id)
    assert report.overall is not None
    assert 0 <= report.overall <= 100
    # sub-scores present (sample repo has exported functions)
    assert report.sub_scores.test_coverage is not None
    # the trend has at least the one point just recorded
    assert len(report.trend) >= 1
    # draggers expose the gaps behind each sub-score
    assert "test_coverage" in report.draggers


def test_health_trend_grows_on_reindex(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    before = len(engine.health_report(rec.repo_id).trend)
    engine.index(str(sample_repo), force_reindex=True)
    after = len(engine.health_report(rec.repo_id).trend)
    assert after == before + 1
