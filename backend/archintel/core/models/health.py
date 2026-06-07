"""Repo health-score models (docs/17 §17.1–17.2).

A single 0–100 score per repo, decomposed into four sub-scores, derived entirely from the
gap layer + call graph. Sub-scores are `None` when undefined (e.g. no exported API) so the
overall can renormalize over present components rather than count a null as zero.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SubScores(BaseModel):
    test_coverage: float | None = None
    doc_coverage: float | None = None
    staleness: float | None = None
    dead_code: float | None = None


class HealthScore(BaseModel):
    repo_id: str
    overall: float | None = None
    sub_scores: SubScores = Field(default_factory=SubScores)
    chunk_count: int = 0
    exported_count: int = 0
    staleness_confidence: str = "high"   # "high" | "low" (low = no commit timestamps)
    commit_sha: str | None = None
    computed_at: int = 0


class HealthTrendPoint(BaseModel):
    computed_at: int
    commit_sha: str | None = None
    overall: float | None = None


class HealthDragger(BaseModel):
    """A gap pulling a sub-score down (docs/17 §17.5)."""

    gap_id: str
    type: str
    severity: str
    score: float
    title: str
    file: str | None = None
    start_line: int | None = None
    end_line: int | None = None


class HealthReport(BaseModel):
    """GET /repo-health envelope (docs/17 §17.5)."""

    repo_id: str
    overall: float | None = None
    sub_scores: SubScores = Field(default_factory=SubScores)
    computed_at: int | None = None
    commit_sha: str | None = None
    staleness_confidence: str = "high"
    trend: list[HealthTrendPoint] = Field(default_factory=list)
    draggers: dict[str, list[HealthDragger]] = Field(default_factory=dict)
