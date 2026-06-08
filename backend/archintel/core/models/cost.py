"""Cost-tracking models (docs/20 §20.3–20.4)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CostBucket(BaseModel):
    key: str
    usd: float
    local: bool = False


class CostSummary(BaseModel):
    """GET /cost/summary envelope (docs/20 §20.4)."""

    total_usd: float
    period: str
    by_repo: list[CostBucket] = Field(default_factory=list)
    by_provider: list[CostBucket] = Field(default_factory=list)
    by_operation: list[CostBucket] = Field(default_factory=list)


class RepoCostReport(BaseModel):
    """GET /cost/repo/{repo_id} envelope (docs/20 §20.4)."""

    repo_id: str
    total_usd: float
    index_cost_usd: float
    by_operation: list[CostBucket] = Field(default_factory=list)
    embed_tokens: int = 0
    llm_prompt_tokens: int = 0
    llm_completion_tokens: int = 0
