"""Integration test: indexing runs gap detection and /repo-gaps serves ranked gaps."""

from __future__ import annotations

import pytest

from archintel.core.engine import ArchIntelEngine, RepoNotFoundError
from archintel.core.models.gap import GapType


def test_index_detects_gaps_and_engine_serves_them(
    engine: ArchIntelEngine, sample_repo, monkeypatch
):
    # exercises `untested`, which is experimental (off by default) since the v2 benchmark
    monkeypatch.setenv("GAP_EXPERIMENTAL_DETECTORS", "1")
    rec = engine.index(str(sample_repo))
    # the sample repo HAS a test for verify_token but routing.py functions are untested
    page = engine.gaps(rec.repo_id)
    assert page.total > 0
    types = {g.type for g in page.gaps}
    # routing.py's exported functions are untested → UNTESTED gaps expected
    assert GapType.UNTESTED in types
    # gaps are ranked by score
    scores = [g.score for g in page.gaps]
    assert scores == sorted(scores, reverse=True)
    # run info recorded
    assert page.computed_at is not None


def test_gaps_filter_by_family(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    coverage = engine.gaps(rec.repo_id, family="coverage")
    assert coverage.total >= 1
    assert all(g.family.value == "coverage" for g in coverage.gaps)


def test_status_reports_gap_and_edge_counts(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    st = engine.status(rec.repo_id)
    assert st.gap_count > 0
    assert st.gaps_computed_at is not None


def test_has_test_lights_up_when_tests_indexed(engine: ArchIntelEngine, sample_repo):
    # sample_repo includes tests/test_auth.py calling verify_token → verify_token has_test,
    # so verify_token should NOT be flagged UNTESTED.
    rec = engine.index(str(sample_repo))
    page = engine.gaps(rec.repo_id, family="coverage", limit=500)
    untested_titles = [g.title for g in page.gaps if g.type is GapType.UNTESTED]
    assert not any("verify_token" in t for t in untested_titles)


def test_gaps_filter_by_chunk_id(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    allgaps = engine.gaps(rec.repo_id, limit=500)
    assert allgaps.gaps
    target = allgaps.gaps[0].primary_chunk_id
    page = engine.gaps(rec.repo_id, chunk_id=target, limit=500)
    assert page.gaps
    assert all(g.primary_chunk_id == target for g in page.gaps)


def test_gaps_before_ready_raises(engine: ArchIntelEngine):
    with pytest.raises(RepoNotFoundError):
        engine.gaps("unknown-repo")
