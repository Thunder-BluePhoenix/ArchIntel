"""Unit tests for the health-score formula + edge cases (docs/17 §17.2)."""

from __future__ import annotations

from archintel.core.health.score import compute_health
from archintel.core.models.chunk import Chunk, ChunkType, Language
from archintel.core.models.gap import (
    Gap,
    GapEvidence,
    GapFamily,
    GapType,
    Severity,
)


def mk(name, *, ctype=ChunkType.FUNCTION, exported=True, has_test=False, doc=None, ts=None):
    sp = f"m.{name}"
    return Chunk(
        chunk_id=sp, repo_id="r", type=ctype, name=name, file="m.py", language=Language.PYTHON,
        code="def f(): ...", symbol_path=sp, start_line=1, end_line=3, content_hash="h" + name,
        is_exported=exported, has_test=has_test, docstring=doc, last_modified_ts=ts,
    )


def _orphan_gap(chunk_id):
    return Gap(gap_id="g" + chunk_id, repo_id="r", type=GapType.ORPHAN,
               family=GapFamily.COVERAGE, severity=Severity.LOW, score=0.3,
               title="dead", detail="d", primary_chunk_id=chunk_id,
               evidence=[GapEvidence(chunk_id=chunk_id, file="m.py", start_line=1, end_line=3)])


def test_full_marks_when_all_tested_documented():
    chunks = [mk("a", has_test=True, doc="Real docstring here.", ts=100)]
    h = compute_health("r", chunks, [], commit_sha="abc")
    assert h.sub_scores.test_coverage == 100.0
    assert h.sub_scores.doc_coverage == 100.0
    assert h.sub_scores.dead_code == 100.0
    assert h.overall is not None and h.overall > 90


def test_untested_drops_test_coverage():
    chunks = [
        mk("a", has_test=True, doc="Doc one here."),
        mk("b", has_test=False, doc="Doc two here."),
    ]
    h = compute_health("r", chunks, [])
    assert h.sub_scores.test_coverage == 50.0


def test_empty_repo_overall_none():
    h = compute_health("r", [], [])
    assert h.overall is None
    assert h.sub_scores.test_coverage is None


def test_no_exports_renormalizes_over_present_subscores():
    # only private chunks → test/doc undefined (None); overall from staleness+dead only
    chunks = [mk("_priv", exported=False, ts=100)]
    h = compute_health("r", chunks, [])
    assert h.sub_scores.test_coverage is None
    assert h.sub_scores.doc_coverage is None
    assert h.sub_scores.staleness == 100.0  # no staleness gaps
    assert h.sub_scores.dead_code == 100.0
    assert h.overall == 100.0  # renormalized over the two present sub-scores


def test_dead_code_reflects_orphans():
    chunks = [mk("a", exported=False), mk("b", exported=False)]
    h = compute_health("r", chunks, [_orphan_gap("m.a")])
    assert h.sub_scores.dead_code == 50.0  # 1 of 2 chunks is orphaned


def test_staleness_confidence_low_without_timestamps():
    chunks = [mk("a", has_test=True, doc="Doc here now.")]  # ts=None
    h = compute_health("r", chunks, [])
    assert h.staleness_confidence == "low"
