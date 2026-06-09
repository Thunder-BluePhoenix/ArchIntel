"""Compute chunking-quality metrics over a resolved chunk set (docs/21 §21.2–21.4).

Runs after the GRAPHING phase, where the builder has filled `calls_out`/`called_by` on the
chunks in place — so every metric is a cheap aggregate over the chunk list. Warnings are
advisory (docs/21 §21.4): they calibrate trust, they don't fail the index.
"""

from __future__ import annotations

import time

from archintel.core.chunking.base import is_test_path
from archintel.core.models.chunk import Chunk, ChunkType
from archintel.core.models.quality import ChunkQualityMetrics, ChunkSizeDistribution

_CHARS_PER_TOKEN = 4
_DOCUMENTABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS}
_DOC_MIN_CHARS = 10


def _pct(sorted_vals: list[int], q: float) -> int:
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, int(q * (len(sorted_vals) - 1)))
    return sorted_vals[idx]


def compute_quality_metrics(
    chunks: list[Chunk], *, commit_sha: str | None = None
) -> ChunkQualityMetrics:
    total = len(chunks)
    if total == 0:
        return ChunkQualityMetrics(computed_at=int(time.time()), commit_sha=commit_sha)

    sizes = sorted(len(c.code) // _CHARS_PER_TOKEN for c in chunks)
    dist = ChunkSizeDistribution(
        p10=_pct(sizes, 0.10), p50=_pct(sizes, 0.50), p90=_pct(sizes, 0.90),
        p99=_pct(sizes, 0.99), max=sizes[-1],
    )

    # oversize: continuation chunks (`name#partN`) mark a function that hit the split
    oversize = sum(1 for c in chunks if "#part" in c.symbol_path)
    raw_sites = sum(len(c.raw_call_sites) for c in chunks)
    resolved = sum(len(c.calls_out) for c in chunks)

    documentable = [c for c in chunks if c.is_exported and c.type in _DOCUMENTABLE]
    documented = sum(
        1 for c in documentable if c.docstring and len(c.docstring.strip()) >= _DOC_MIN_CHARS
    )

    test_files = {c.file for c in chunks if is_test_path(c.file)}
    test_files_with_chunk = {c.file for c in chunks if c.type is ChunkType.TEST}
    orphans = sum(
        1 for c in chunks if not c.called_by and not c.is_entrypoint and not c.is_exported
    )

    m = ChunkQualityMetrics(
        chunk_size_distribution=dist,
        oversize_rate=round(oversize / total, 4),
        call_resolution_rate=round(resolved / raw_sites, 4) if raw_sites else 0.0,
        docstring_coverage_rate=round(documented / len(documentable), 4) if documentable else 0.0,
        test_detection_rate=(
            round(len(test_files_with_chunk & test_files) / len(test_files), 4)
            if test_files else 1.0
        ),
        orphan_rate=round(orphans / total, 4),
        avg_calls_out=round(sum(len(c.calls_out) for c in chunks) / total, 3),
        avg_called_by=round(sum(len(c.called_by) for c in chunks) / total, 3),
        warnings=[],
        computed_at=int(time.time()),
        commit_sha=commit_sha,
    )
    m.warnings = _warnings(m, has_tests=bool(test_files))
    return m


def _warnings(m: ChunkQualityMetrics, *, has_tests: bool) -> list[str]:
    w: list[str] = []
    if m.oversize_rate > 0.05:
        w.append("Many chunks are oversized — the chunker is struggling with this codebase "
                 "(very long/generated/minified code). Retrieval precision may be reduced.")
    if m.call_resolution_rate < 0.40:
        w.append("Low call-resolution rate — the resolver may not understand this codebase's "
                 "import patterns (dynamic/star imports). Graph-based features will be weaker.")
    if m.orphan_rate > 0.30:
        w.append("High orphan rate — possible resolver failure or a dead-heavy codebase. "
                 "Dead-code gaps may be unreliable here.")
    if has_tests and m.test_detection_rate < 0.70:
        w.append("Tests were found in the tree but few produced test chunks — test-coverage "
                 "signals may be inaccurate.")
    if m.avg_calls_out == 0 and m.avg_called_by == 0:
        w.append("Call graph degree is ~0 — the resolver resolved no edges on this repo.")
    return w
