"""GapDetector protocol + shared context (docs/06 §6.5, docs/24 §3).

Detectors receive a `GapContext` (the repo's chunks + cheap precomputed lookups) and emit
`RawGap`s — pre-scoring findings. The runner+scorer turn RawGaps into ranked `Gap`s.
Detectors must set `confidence < 1.0` for heuristic detection and always include evidence.
"""

from __future__ import annotations

import ast
import re
from collections import deque
from dataclasses import dataclass, field
from functools import cached_property
from typing import Protocol, runtime_checkable

from archintel.core.graph.symbols import short_name
from archintel.core.models.chunk import Chunk, ChunkType
from archintel.core.models.gap import GapEvidence, GapFamily, GapType

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Path segments that mark non-library code: findings like "untested"/"undocumented" don't apply.
_NON_LIBRARY_DIRS = {"tests", "test", "testing", "examples", "example", "docs", "doc",
                     "scripts", "benchmarks", "bench", "samples"}
# History-based detectors need real history; a shallow clone gives every file one commit.
MIN_HISTORY_CHURN = 3


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (name.startswith("test_") or name.endswith(("_test.py", ".test.ts", ".test.js",
            ".spec.ts", ".spec.js")) or name == "conftest.py"
            or any(seg in ("tests", "test") for seg in path.split("/")[:-1]))


def is_library_code(chunk: Chunk) -> bool:
    """True for shipped code — not tests, examples, docs, or scripts."""
    if chunk.type in (ChunkType.TEST, ChunkType.DOC) or is_test_file(chunk.file):
        return False
    return not any(seg in _NON_LIBRARY_DIRS for seg in chunk.file.split("/")[:-1])


def is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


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

    # ── lazily-built repo-wide lookups (computed once, only if a detector asks) ──
    @cached_property
    def idents(self) -> dict[str, frozenset[str]]:
        """chunk_id → identifiers appearing in its code (incl. strings/comments: precision bias)."""
        return {c.chunk_id: frozenset(_IDENT_RE.findall(c.code)) for c in self.chunks}

    @cached_property
    def class_short_names(self) -> frozenset[str]:
        """Short names of every class defined in the repo (to tell in-repo bases from external)."""
        return frozenset(c.name for c in self.chunks if c.type is ChunkType.CLASS)

    @cached_property
    def _ident_index(self) -> dict[str, list[Chunk]]:
        idx: dict[str, list[Chunk]] = {}
        for c in self.chunks:
            for tok in self.idents[c.chunk_id]:
                idx.setdefault(tok, []).append(c)
        return idx

    def referencing_chunks(self, chunk: Chunk, *, include_docs: bool = False) -> list[Chunk]:
        """Other chunks whose code mentions `chunk`'s short name — any reference, not just a
        resolved call (catches `f` passed as a value, `self.m()` polymorphism, re-exports).

        A CLASS chunk that *contains* `chunk` (its own methods) only counts if the name also
        appears outside `chunk`'s own lines.
        """
        name = short_name(chunk.symbol_path)
        out: list[Chunk] = []
        for o in self._ident_index.get(name, []):
            if o.chunk_id == chunk.chunk_id or (o.type is ChunkType.DOC and not include_docs):
                continue
            if (o.type is ChunkType.CLASS and o.file == chunk.file
                    and o.start_line <= chunk.start_line and o.end_line >= chunk.end_line):
                lines = o.code.splitlines()
                lo, hi = chunk.start_line - o.start_line, chunk.end_line - o.start_line + 1
                rest = "\n".join(lines[:lo] + lines[hi:])
                if name not in _IDENT_RE.findall(rest):
                    continue
            out.append(o)
        return out

    @cached_property
    def test_reachable(self) -> frozenset[str]:
        """chunk_ids reachable from any test via resolved calls (indirect coverage)."""
        seen: set[str] = set()
        queue = deque(c.chunk_id for c in self.chunks
                      if c.type is ChunkType.TEST or is_test_file(c.file))
        while queue:
            cid = queue.popleft()
            for nxt in self.by_id[cid].calls_out if cid in self.by_id else []:
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return frozenset(seen)

    def is_tested(self, chunk: Chunk) -> bool:
        """Direct test edge, name convention, reachable from a test, or named in a test file."""
        if chunk.has_test or chunk.chunk_id in self.test_reachable:
            return True
        return any(o.type is ChunkType.TEST or is_test_file(o.file)
                   for o in self.referencing_chunks(chunk))

    @cached_property
    def module_level_names(self) -> frozenset[str]:
        """Every name importable from a repo module: defs, assignments, re-exported imports,
        and the modules/packages themselves (`from flask import json`)."""
        names: set[str] = set(self.known_short_names)
        for c in self.chunks:
            if c.type is not ChunkType.MODULE:
                continue
            parts = c.symbol_path.split(".")
            names.update(p for p in parts if p != "__init__")
            try:
                tree = ast.parse(c.code)
            except SyntaxError:
                names.update(_IDENT_RE.findall(c.code))  # can't parse → be permissive
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names.update((a.asname or a.name).split(".")[0] for a in node.names)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    names.add(node.id)
        return frozenset(names)

    @property
    def history_available(self) -> bool:
        """False on a shallow clone: churn/authorship are meaningless with one commit."""
        return self.max_churn >= MIN_HISTORY_CHURN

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
