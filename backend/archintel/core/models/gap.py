"""Gap models + enums (docs/04 §4.3, docs/02 §2.3)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class GapType(str, Enum):
    # coverage
    UNTESTED = "untested"
    UNDOCUMENTED = "undocumented"
    ORPHAN = "orphan"
    NO_ERROR_HANDLING = "no_error_handling"
    # consistency
    DOCSTRING_DRIFT = "docstring_drift"
    DOC_CODE_DRIFT = "doc_code_drift"
    TEST_CODE_DRIFT = "test_code_drift"
    CONTRACT_DRIFT = "contract_drift"
    # staleness
    STALE_DOC = "stale_doc"
    STALE_NEIGHBORHOOD = "stale_neighborhood"
    STALE_TEST = "stale_test"
    # optimization (structural quality)
    GOD_FUNCTION = "god_function"
    NPLUS1_QUERY = "nplus1_query"
    SECURITY_PATTERN = "security_pattern"
    SYNC_IN_ASYNC = "sync_in_async"
    MISSING_PAGINATION = "missing_pagination"


class GapFamily(str, Enum):
    COVERAGE = "coverage"
    CONSISTENCY = "consistency"
    STALENESS = "staleness"
    OPTIMIZATION = "optimization"


class Severity(str, Enum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# Family of each gap type (single source of truth).
GAP_FAMILY: dict[GapType, GapFamily] = {
    GapType.UNTESTED: GapFamily.COVERAGE,
    GapType.UNDOCUMENTED: GapFamily.COVERAGE,
    GapType.ORPHAN: GapFamily.COVERAGE,
    GapType.NO_ERROR_HANDLING: GapFamily.COVERAGE,
    GapType.DOCSTRING_DRIFT: GapFamily.CONSISTENCY,
    GapType.DOC_CODE_DRIFT: GapFamily.CONSISTENCY,
    GapType.TEST_CODE_DRIFT: GapFamily.CONSISTENCY,
    GapType.CONTRACT_DRIFT: GapFamily.CONSISTENCY,
    GapType.STALE_DOC: GapFamily.STALENESS,
    GapType.STALE_NEIGHBORHOOD: GapFamily.STALENESS,
    GapType.STALE_TEST: GapFamily.STALENESS,
    GapType.GOD_FUNCTION: GapFamily.OPTIMIZATION,
    GapType.NPLUS1_QUERY: GapFamily.OPTIMIZATION,
    GapType.SECURITY_PATTERN: GapFamily.OPTIMIZATION,
    GapType.SYNC_IN_ASYNC: GapFamily.OPTIMIZATION,
    GapType.MISSING_PAGINATION: GapFamily.OPTIMIZATION,
}


class GapEvidence(BaseModel):
    chunk_id: str
    file: str
    start_line: int
    end_line: int
    snippet: str | None = None
    related_chunk_id: str | None = None


class Gap(BaseModel):
    gap_id: str
    repo_id: str
    type: GapType
    family: GapFamily
    severity: Severity
    score: float

    title: str
    detail: str
    suggestion: str | None = None

    primary_chunk_id: str
    evidence: list[GapEvidence] = Field(default_factory=list)

    # score components (docs/02 §2.3.4) — kept for transparency/tuning
    type_weight: float = 0.0
    impact: float = 0.0
    recency_factor: float = 0.0
    confidence: float = 0.0
    detector: str = ""
    detector_version: int = 1
    detected_at: int = 0
    # gap age — how long this gap has existed
    first_seen_at: int | None = None   # unix timestamp when first detected


class GapsResponse(BaseModel):
    """GET /repo-gaps envelope (docs/05 §5.5, docs/09 §9.5.3)."""

    repo_id: str
    total: int
    counts_by_family: dict[str, int] = Field(default_factory=dict)
    counts_by_severity: dict[str, int] = Field(default_factory=dict)
    gaps: list[Gap] = Field(default_factory=list)
    gaps_computed_at: int | None = None
    gaps_commit_sha: str | None = None
    index_age_days: int | None = None
    stale: bool = False
    freshness_note: str | None = None
