"""GapDetector protocol + shared context (docs/06 §6.5, docs/24 §3).

Detectors receive a `GapContext` (the repo's chunks + cheap precomputed lookups) and emit
`RawGap`s — pre-scoring findings. The runner+scorer turn RawGaps into ranked `Gap`s.
Detectors must set `confidence < 1.0` for heuristic detection and always include evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from archintel.core.graph.symbols import short_name
from archintel.core.models.chunk import Chunk
from archintel.core.models.gap import GapEvidence, GapFamily, GapType


@dataclass
class GapContext:
    """Everything a detector needs, computed once per repo."""

    repo_id: str
    chunks: list[Chunk]
    by_id: dict[str, Chunk] = field(default_factory=dict)
    known_short_names: set[str] = field(default_factory=set)
    max_in_degree: int = 1
    newest_ts: int = 0
    max_churn: int = 1   # max churn_count seen in this repo (for normalization)
    # files touched by any revert commit — used by RevertRiskDetector
    reverted_files: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def build(
        cls,
        repo_id: str,
        chunks: list[Chunk],
        *,
        reverted_files: frozenset[str] | None = None,
    ) -> GapContext:
        by_id = {c.chunk_id: c for c in chunks}
        known = {short_name(c.symbol_path) for c in chunks}
        max_in = max((len(c.called_by) for c in chunks), default=0) or 1
        newest = max((c.last_modified_ts or 0 for c in chunks), default=0)
        max_churn = max((c.churn_count or 0 for c in chunks), default=0) or 1
        return cls(
            repo_id=repo_id, chunks=chunks, by_id=by_id,
            known_short_names=known, max_in_degree=max_in, newest_ts=newest,
            max_churn=max_churn,
            reverted_files=reverted_files or frozenset(),
        )

    def impact(self, chunk: Chunk) -> float:
        """Normalized fan-in (0..1) — how depended-upon this chunk is."""
        return round(len(chunk.called_by) / self.max_in_degree, 4)

    def churn_factor(self, chunk: Chunk) -> float:
        """Normalized commit frequency (0..1). High = frequently changed = higher risk."""
        if chunk.churn_count is None:
            return 0.0
        return round(min(1.0, chunk.churn_count / self.max_churn), 4)

    def line_count(self, chunk: Chunk) -> int:
        return chunk.end_line - chunk.start_line + 1

    def evidence_for(self, chunk: Chunk, related_chunk_id: str | None = None) -> GapEvidence:
        snippet = chunk.code if len(chunk.code) <= 200 else chunk.code[:200] + " …"
        return GapEvidence(
            chunk_id=chunk.chunk_id, file=chunk.file,
            start_line=chunk.start_line, end_line=chunk.end_line,
            snippet=snippet, related_chunk_id=related_chunk_id,
        )


@dataclass
class RawGap:
    """A pre-scoring finding emitted by a detector."""

    type: GapType
    primary_chunk_id: str
    title: str
    detail: str
    confidence: float
    impact: float = 0.0
    recency_factor: float = 0.0
    churn_factor: float = 0.0   # normalized commit frequency — high = more urgent
    suggestion: str | None = None
    evidence: list[GapEvidence] = field(default_factory=list)

    @property
    def family(self) -> GapFamily:
        from archintel.core.models.gap import GAP_FAMILY

        return GAP_FAMILY[self.type]


@runtime_checkable
class GapDetector(Protocol):
    name: str
    family: GapFamily
    version: int

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """Inspect the context and emit RawGaps (idempotent, side-effect free)."""
        ...
