"""Chunking-quality metrics (docs/21) — intrinsic pipeline-quality signals per index."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChunkSizeDistribution(BaseModel):
    p10: int = 0
    p50: int = 0
    p90: int = 0
    p99: int = 0
    max: int = 0


class ChunkQualityMetrics(BaseModel):
    """Did chunking + resolution actually work on this repo? (docs/21 §21.2)."""

    chunk_size_distribution: ChunkSizeDistribution = Field(default_factory=ChunkSizeDistribution)
    oversize_rate: float = 0.0            # chunks that hit the oversize split / total
    call_resolution_rate: float = 0.0     # resolved intra-repo call sites / total raw call sites
    docstring_coverage_rate: float = 0.0  # exported documentable symbols with a real docstring
    test_detection_rate: float = 0.0      # test-path files that produced ≥1 TEST chunk
    orphan_rate: float = 0.0              # chunks with no callers, not exported/entrypoint
    avg_calls_out: float = 0.0
    avg_called_by: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    computed_at: int = 0
    commit_sha: str | None = None
