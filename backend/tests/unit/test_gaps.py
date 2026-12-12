"""Unit tests for gap detectors + scorer (docs/06 §6.5, docs/02 §2.3)."""

from __future__ import annotations

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.gaps.consistency import DocstringDriftDetector
from archintel.core.gaps.coverage import (
    NoErrorHandlingDetector,
    OrphanDetector,
    UndocumentedDetector,
    UntestedDetector,
)
from archintel.core.gaps.runner import run_detectors
from archintel.core.gaps.scorer import bucket_severity, score
from archintel.core.models.chunk import Chunk, ChunkType, Language
from archintel.core.models.gap import GapType, Severity


def mk(name, *, ctype=ChunkType.FUNCTION, exported=True, has_test=False, doc=None,
       called_by=None, calls_out=None, code="def f():\n    return 1", signature="()",
       external_calls=None, entrypoint=False, ctype_doc_file="m.py", ts=None) -> Chunk:
    sp = f"m.{name}"
    return Chunk(
        chunk_id=sp, repo_id="r", type=ctype, name=name, file=ctype_doc_file,
        language=Language.PYTHON, code=code, symbol_path=sp, start_line=1, end_line=3,
        content_hash="h" + name, is_exported=exported, has_test=has_test, docstring=doc,
        called_by=called_by or [], calls_out=calls_out or [], signature=signature,
        external_calls=external_calls or [], is_entrypoint=entrypoint, last_modified_ts=ts,
    )


def _ctx(chunks):
    return GapContext.build("r", chunks)


def test_untested_flags_exported_untested_function():
    gaps = UntestedDetector().detect(_ctx([mk("public_fn", has_test=False)]))
    assert len(gaps) == 1 and gaps[0].type is GapType.UNTESTED


def test_untested_skips_tested_and_private():
    chunks = [mk("tested", has_test=True), mk("_private", exported=False)]
    assert UntestedDetector().detect(_ctx(chunks)) == []


def test_undocumented_flags_missing_docstring():
    gaps = UndocumentedDetector().detect(_ctx([mk("f", doc=None)]))
    assert gaps and gaps[0].type is GapType.UNDOCUMENTED
    # a real docstring clears it
    assert UndocumentedDetector().detect(_ctx([mk("g", doc="Does a real thing properly.")])) == []


def test_orphan_flags_uncalled_private():
    gaps = OrphanDetector().detect(_ctx([mk("helper", exported=False, called_by=[])]))
    assert gaps and gaps[0].type is GapType.ORPHAN
    # exported is not orphan; called is not orphan
    assert OrphanDetector().detect(_ctx([mk("api", exported=True)])) == []
    assert OrphanDetector().detect(_ctx([mk("used", exported=False, called_by=["x"])])) == []


def test_no_error_handling_flags_io_without_try():
    io_code = "def fetch():\n    return requests.get(u)"
    io = mk("fetch", external_calls=["requests.get"], code=io_code)
    gaps = NoErrorHandlingDetector().detect(_ctx([io]))
    assert gaps and gaps[0].type is GapType.NO_ERROR_HANDLING
    safe_code = (
        "def fetch2():\n    try:\n        return requests.get(u)\n"
        "    except Exception:\n        return None"
    )
    safe = mk("fetch2", external_calls=["requests.get"], code=safe_code)
    assert NoErrorHandlingDetector().detect(_ctx([safe])) == []


def test_docstring_drift_flags_phantom_param():
    c = mk("f", doc="Does x.\n\n:param ttl: time to live\n", signature="(self, token)")
    gaps = DocstringDriftDetector().detect(_ctx([c]))
    assert gaps and gaps[0].type is GapType.DOCSTRING_DRIFT
    assert "ttl" in gaps[0].title


def test_docstring_drift_clean_when_params_match():
    c = mk("f", doc="Does x.\n\n:param token: the token\n", signature="(self, token)")
    assert DocstringDriftDetector().detect(_ctx([c])) == []


def test_scorer_and_severity_monotonic():
    high = RawGap(type=GapType.UNTESTED, primary_chunk_id="a", title="", detail="",
                  confidence=1.0, impact=1.0)
    low = RawGap(type=GapType.ORPHAN, primary_chunk_id="b", title="", detail="",
                 confidence=0.5, impact=0.0)
    assert score(high) > score(low)
    assert bucket_severity(0.9) is Severity.CRITICAL
    assert bucket_severity(0.1) is Severity.INFO


def test_runner_dedupes_and_ranks(monkeypatch):
    # exercises `untested`, which is experimental (off by default) since the v2 benchmark
    monkeypatch.setenv("GAP_EXPERIMENTAL_DETECTORS", "1")
    chunks = [
        mk("untested_hub", has_test=False, called_by=["x", "y", "z"]),
        mk("documented_tested", has_test=True, doc="Real docstring here."),
    ]
    gaps = run_detectors("r", chunks)
    # the untested hub should be flagged and rank highly (high impact)
    assert any(g.type is GapType.UNTESTED for g in gaps)
    ids = [g.gap_id for g in gaps]
    assert len(ids) == len(set(ids))  # no duplicate gap_ids
    assert gaps == sorted(gaps, key=lambda g: -g.score)  # ranked
