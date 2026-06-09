"""Chunking-quality metrics computed + surfaced on status (docs/21, Phase 1/3)."""

from __future__ import annotations

from archintel.core.engine import ArchIntelEngine
from archintel.core.metrics.quality import compute_quality_metrics
from archintel.core.models.chunk import Chunk, ChunkType, Language


def test_metrics_on_status(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    status = engine.status(rec.repo_id)
    m = status.chunk_quality_metrics
    assert m is not None
    assert 0.0 <= m.oversize_rate <= 1.0
    assert 0.0 <= m.call_resolution_rate <= 1.0
    assert 0.0 <= m.orphan_rate <= 1.0
    assert m.chunk_size_distribution.max >= m.chunk_size_distribution.p50
    assert isinstance(status.quality_warnings, list)


def _c(sp, *, ctype=ChunkType.FUNCTION, raw=None, calls=None, exported=True, doc=None, code="x"):
    return Chunk(
        chunk_id=sp, repo_id="r", type=ctype, name=sp.split(".")[-1], file="m.py",
        language=Language.PYTHON, code=code, symbol_path=sp, start_line=1, end_line=2,
        content_hash="h" + sp, is_exported=exported, docstring=doc,
        raw_call_sites=raw or [], calls_out=calls or [],
    )


def test_resolution_rate_and_warnings():
    # 1 of 2 raw call sites resolved → 0.5 resolution
    chunks = [
        _c("m.a", raw=["b", "external_thing"], calls=["m.b"], doc="Does a thing properly."),
        _c("m.b"),
    ]
    m = compute_quality_metrics(chunks, commit_sha="abc")
    assert m.call_resolution_rate == 0.5
    assert m.commit_sha == "abc"
    assert m.docstring_coverage_rate == 0.5  # only m.a has a real docstring


def test_oversize_rate_counts_part_chunks():
    chunks = [_c("m.big"), _c("m.big#part2", exported=False), _c("m.big#part3", exported=False)]
    m = compute_quality_metrics(chunks)
    assert round(m.oversize_rate, 2) == round(2 / 3, 2)


def test_empty_repo_is_safe():
    m = compute_quality_metrics([])
    assert m.oversize_rate == 0.0 and m.chunk_size_distribution.max == 0
