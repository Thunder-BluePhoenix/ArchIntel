"""Unit tests for intent classification + gap selection/injection (docs/09 §9.1–9.2)."""

from __future__ import annotations

from archintel.core.models.gap import (
    Gap,
    GapEvidence,
    GapFamily,
    GapType,
    Severity,
)
from archintel.core.reasoning import gap_inject
from archintel.core.reasoning.intent import classify


def _gap(gid, chunk_id, score=0.7, sev=Severity.MEDIUM, gtype=GapType.UNTESTED):
    return Gap(
        gap_id=gid, repo_id="r", type=gtype, family=GapFamily.COVERAGE, severity=sev,
        score=score, title=f"gap {gid}", detail="d", primary_chunk_id=chunk_id,
        evidence=[GapEvidence(chunk_id=chunk_id, file="a.py", start_line=1, end_line=3)],
    )


class _FakeGapStore:
    def __init__(self, by_chunk: dict[str, list[Gap]], repo_pool: list[Gap] | None = None):
        self._by_chunk = by_chunk
        self._pool = repo_pool or []

    def gaps_for_chunks(self, repo_id, chunk_ids):
        out = []
        for cid in chunk_ids:
            out.extend(self._by_chunk.get(cid, []))
        return out

    def query(self, repo_id, *, family=None, gap_type=None, min_severity=None,
              path_prefix=None, sort="score", limit=50, offset=0):
        from archintel.core.store.gapstore import GapPage

        return GapPage(gaps=self._pool[:limit], total=len(self._pool),
                       counts_by_family={}, counts_by_severity={},
                       computed_at=1, commit_sha="abc")


# ── intent ──
def test_gap_shaped_query_high_confidence():
    qi = classify("which functions have no test?")
    assert qi.inject_gaps and qi.gap_confidence == "high"
    assert qi.gap_shaped >= 0.5
    assert GapFamily.COVERAGE in qi.gap_families


def test_factual_query_not_gap_shaped():
    qi = classify("how does request routing work?")
    assert qi.inject_gaps is False
    assert qi.gap_shaped < 0.3


def test_staleness_query_detected():
    qi = classify("what documentation is outdated?")
    assert qi.inject_gaps
    assert GapFamily.STALENESS in qi.gap_families


def test_relational_query():
    qi = classify("what depends on the database layer?")
    assert qi.relational == 1.0


# ── selection ──
def test_explicit_gap_query_injects_high():
    store = _FakeGapStore(by_chunk={}, repo_pool=[_gap("g1", "c1"), _gap("g2", "c2")])
    qi = classify("which functions are untested?")
    gaps, conf = gap_inject.select_gaps(store, "r", ["c1"], qi)
    assert conf == "high" and len(gaps) >= 1


def test_adjacency_gate_volunteers_on_factual_query():
    # factual query, but retrieved chunks carry MEDIUM gaps on >30% of seeds
    store = _FakeGapStore(by_chunk={"c1": [_gap("g1", "c1", sev=Severity.MEDIUM)]})
    qi = classify("how does auth work?")  # not gap-shaped
    gaps, conf = gap_inject.select_gaps(store, "r", ["c1", "c2"], qi)
    assert conf == "low" and len(gaps) == 1  # volunteered via adjacency gate


def test_adjacency_gate_quiet_when_no_gaps():
    store = _FakeGapStore(by_chunk={})
    qi = classify("how does auth work?")
    gaps, conf = gap_inject.select_gaps(store, "r", ["c1", "c2"], qi)
    assert conf is None and gaps == []


# ── rendering ──
def test_render_high_confidence_block():
    inj = gap_inject.render([_gap("g1", "c1")], "high")
    assert "GAP CONTEXT (absence signals)" in inj.block
    assert inj.gap_ids == ["g1"]
    assert inj.citations and inj.citations[0].via == "gap"


def test_render_low_confidence_marks_volunteered():
    inj = gap_inject.render([_gap("g1", "c1")], "low")
    assert "possibly-relevant — volunteered" in inj.block
    assert "[low-confidence]" in inj.block


def test_render_empty_when_nothing_selected():
    inj = gap_inject.render([], None)
    assert inj.block == "" and inj.gap_ids == []
