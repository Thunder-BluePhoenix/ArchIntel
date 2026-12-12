"""Diff-aware chat models (docs/16)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from archintel.core.models.chat import Citation
from archintel.core.models.gap import Gap


class ChangeStatus(str, Enum):
    ADDED = "added"
    CHANGED = "changed"
    DELETED = "deleted"
    UNCHANGED = "unchanged"


class DiffStats(BaseModel):
    files_changed: int = 0
    additions: int = 0
    deletions: int = 0


class BlastRadius(BaseModel):
    """Who is affected by the change (docs/16 §16.4)."""

    direct_callers: list[str] = Field(default_factory=list)    # symbol paths, 1 hop
    indirect_callers: list[str] = Field(default_factory=list)  # >1 hop
    untested_callers: list[str] = Field(default_factory=list)  # callers lacking a test
    summary: str = ""


class GapDelta(BaseModel):
    """Gaps introduced vs resolved by the change, scoped to changed files (docs/16 §16.5)."""

    introduced: list[Gap] = Field(default_factory=list)
    resolved: list[Gap] = Field(default_factory=list)


class DiffCitation(Citation):
    change_status: ChangeStatus = ChangeStatus.UNCHANGED


class DiffChatRequest(BaseModel):
    repo_id: str
    message: str
    # one of: explicit unified-diff text, a base/head pair (git diff in the clone), or a PR URL
    diff: str | None = None
    base: str | None = None
    head: str | None = None
    pr_url: str | None = None
    top_k: int = 12
    stream: bool = False
    # False → skip the LLM: return only the deterministic blast radius + gap delta
    # (works offline, costs nothing; `answer` comes back empty).
    answer: bool = True


class DiffChatResponse(BaseModel):
    repo_id: str
    answer: str
    citations: list[DiffCitation] = Field(default_factory=list)
    diff_stats: DiffStats
    blast_radius: BlastRadius
    gap_delta: GapDelta
    provider_used: str = ""
    model_used: str = ""
    estimated_cost_usd: float = 0.0
