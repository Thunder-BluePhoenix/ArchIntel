"""SynapseOS memory-module models (docs/22)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from archintel.core.models.chat import Citation
from archintel.core.models.chunk import Chunk
from archintel.core.models.gap import Gap
from archintel.core.models.graph import GraphSlice


class Episode(BaseModel):
    """A past question + answer for a repo (cross-session episodic memory, docs/22 §22.4)."""

    question: str
    answer: str
    citation_ids: list[str] = Field(default_factory=list)
    created_at: int = 0
    relevance: float = 0.0


class StructuredRecall(BaseModel):
    """Grounded, graph-shaped recall — structure, not prose (docs/22 §22.2.1)."""

    repo_id: str
    query: str
    query_intent: str                       # factual | relational | gap_shaped
    chunks: list[Chunk] = Field(default_factory=list)
    graph_slice: GraphSlice
    gaps: list[Gap] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    episodes: list[Episode] = Field(default_factory=list)


class ConsistencyReport(BaseModel):
    """Pre-write guardrail for a host's code-generating agent (docs/22 §22.3)."""

    similar_existing: list[Chunk] = Field(default_factory=list)
    naming_conventions: dict[str, str] = Field(default_factory=dict)
    calling_conventions: dict[str, str] = Field(default_factory=dict)
    potential_conflicts: list[str] = Field(default_factory=list)
    suggested_symbol_path: str = ""
    confidence: float = 0.0
