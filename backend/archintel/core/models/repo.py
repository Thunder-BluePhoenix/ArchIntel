"""Repo / index models (docs/04 §4.5)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from archintel.core.models.quality import ChunkQualityMetrics


class RepoState(str, Enum):
    QUEUED = "queued"
    CLONING = "cloning"
    PARSING = "parsing"
    CHUNKING = "chunking"
    GRAPHING = "graphing"       # Phase 3+
    EMBEDDING = "embedding"
    DETECTING_GAPS = "detecting_gaps"  # Phase 3+
    READY = "ready"
    FAILED = "failed"


# Ordered progress fractions for the Phase 0 state machine (graphing/gaps skipped).
STATE_PROGRESS: dict[RepoState, float] = {
    RepoState.QUEUED: 0.0,
    RepoState.CLONING: 0.1,
    RepoState.PARSING: 0.2,
    RepoState.CHUNKING: 0.35,
    RepoState.GRAPHING: 0.5,          # Phase 3
    RepoState.EMBEDDING: 0.65,
    RepoState.DETECTING_GAPS: 0.85,   # Phase 3
    RepoState.READY: 1.0,
    RepoState.FAILED: 1.0,
}


class IndexRequest(BaseModel):
    repo_url: str
    ref: str | None = None
    include_globs: list[str] = Field(default_factory=list)
    exclude_globs: list[str] = Field(default_factory=list)
    embedding_model: str | None = None
    force_reindex: bool = False


class IndexResponse(BaseModel):
    repo_id: str
    state: RepoState
    job_id: str
    poll_url: str


class RepoRecord(BaseModel):
    repo_id: str
    repo_url: str
    owner: str
    name: str
    ref: str
    commit_sha: str | None = None
    state: RepoState = RepoState.QUEUED
    embedding_model: str
    chunk_count: int = 0
    languages: dict[str, int] = Field(default_factory=dict)
    indexed_at: int | None = None
    error: str | None = None
    owner_id: str = "local"              # docs/14 §14.3 — user who indexed this repo
    sim_p50: float | None = None         # docs/09 §9.3.2 — p50 similarity calibration
    sim_p90: float | None = None         # p90 similarity calibration


class RepoStatus(BaseModel):
    repo_id: str
    state: RepoState
    progress: float = 0.0
    step_detail: str | None = None
    chunk_count: int = 0
    edge_count: int = 0                   # Phase 3 call graph
    gap_count: int = 0                    # Phase 3 negative retrieval
    gaps_computed_at: int | None = None   # docs/09 §9.5.3
    gaps_commit_sha: str | None = None
    index_cost_usd: float = 0.0           # cost of indexing this repo (docs/20 §20.4)
    chunk_quality_metrics: ChunkQualityMetrics | None = None  # docs/21
    quality_warnings: list[str] = Field(default_factory=list)
    error: str | None = None
