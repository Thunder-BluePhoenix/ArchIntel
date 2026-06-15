"""Chat models (docs/04 §4.6). Phase 0 subset (no gaps yet)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    repo_id: str = ""               # single-repo target
    repo_group_id: str | None = None  # multi-repo group target (docs/13); takes precedence
    message: str
    history: list[ChatMessage] = Field(default_factory=list)
    provider: str | None = None
    top_k: int = 12
    expand_hops: int = 1          # call-graph expansion (Phase 3); 0 disables
    include_gaps: bool = True     # gap injection (Phase 3D)
    stream: bool = False


class Citation(BaseModel):
    chunk_id: str
    file: str
    start_line: int
    end_line: int
    symbol_path: str
    score: float
    via: Literal["vector", "graph", "gap"] = "vector"
    repo_id: str | None = None    # set for multi-repo group answers (docs/13 provenance)
    repo_name: str | None = None


class HoleSignalOut(BaseModel):
    """Serialisable form of a retrieval-confidence hole (docs/09 §9.3)."""
    kind: str        # "likely_absent" | "underdeveloped"
    best_sim: float
    mean_sim: float
    confidence: str  # "high" | "medium"


class ChatResponse(BaseModel):
    repo_id: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    provider_used: str
    model_used: str
    usage: dict[str, int] = Field(default_factory=dict)
    latency_ms: int = 0
    estimated_cost_usd: float = 0.0  # this answer's LLM cost (docs/20 §20.4)
    gaps_referenced: list[str] = Field(default_factory=list)  # gap_ids surfaced (docs/09 §9.2)
    hole_signal: HoleSignalOut | None = None  # docs/09 §9.3 — None means retrieval healthy
    # related commits surfaced from git log (Historical layer)
    commit_snippets: list[str] = Field(default_factory=list)
