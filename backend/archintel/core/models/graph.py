"""Graph export models (docs/04 §4.4) — the shape returned by GET /repo-graph for viz."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    id: str                       # chunk_id (symbol level) or module path (module level)
    name: str
    symbol_path: str
    file: str
    type: str
    language: str = ""
    is_exported: bool = False
    is_entrypoint: bool = False
    has_test: bool = False
    in_degree: int = 0
    out_degree: int = 0
    centrality: float = 0.0
    module: str | None = None


class GraphEdge(BaseModel):
    source: str
    target: str
    kind: str = "call"
    confidence: float = 1.0
    external: bool = False
    weight: int = 1


class GraphSlice(BaseModel):
    repo_id: str
    level: Literal["symbol", "module"] = "module"
    focus: str | None = None
    depth: int | None = None
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    truncated: bool = False
    stats: dict[str, int] = Field(default_factory=dict)


# ── NL graph queries (docs/19) ──
class GraphQueryRequest(BaseModel):
    repo_id: str
    question: str
    confirm: bool = False           # execute even if focus confidence is low


class GraphQueryInterpretation(BaseModel):
    intent: Literal["DEPENDENCY", "CALLEES", "CENTRALITY", "SUBGRAPH", "FULL"]
    focus: str | None = None        # resolved hub symbol
    direction: Literal["in", "out", "both"] = "both"
    depth: int = 2
    level: Literal["symbol", "module"] = "symbol"
    confidence: float = 1.0
    alternatives: list[str] = Field(default_factory=list)
    needs_confirmation: bool = False


class GraphQueryResult(BaseModel):
    interpretation: GraphQueryInterpretation
    slice: GraphSlice | None = None  # None when confirmation is requested first
