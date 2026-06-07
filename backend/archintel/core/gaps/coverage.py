"""Coverage detectors (docs/06 §6.5): something exists but lacks what it should have.

untested · undocumented · orphan · no_error_handling.
"""

from __future__ import annotations

import re

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}
_DOCUMENTABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS}
_DOC_MIN_CHARS = 10
_TRY_RE = re.compile(r"\b(try|except|catch|rescue)\b")


def _trivial_doc(doc: str | None) -> bool:
    if not doc:
        return True
    stripped = doc.strip()
    return len(stripped) < _DOC_MIN_CHARS or stripped.lower() in {"todo", "tbd", "fixme"}


class UntestedDetector:
    name = "coverage.untested"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.is_exported and c.type in _CALLABLE and not c.has_test:
                fan = len(c.called_by)
                out.append(RawGap(
                    type=GapType.UNTESTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Public {c.type.value} `{c.name}` has no test",
                    detail=(f"Exported {c.type.value} with fan-in {fan} and no incoming test "
                            f"edge or `test_{c.name}` convention match."),
                    suggestion=f"Add a unit test exercising `{c.symbol_path}`.",
                    confidence=0.9,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class UndocumentedDetector:
    name = "coverage.undocumented"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.is_exported and c.type in _DOCUMENTABLE and _trivial_doc(c.docstring):
                out.append(RawGap(
                    type=GapType.UNDOCUMENTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Public {c.type.value} `{c.name}` is undocumented",
                    detail=f"Exported {c.type.value} with no (or trivial) docstring.",
                    suggestion=f"Add a docstring describing `{c.name}`'s purpose and params.",
                    confidence=0.85,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class OrphanDetector:
    name = "coverage.orphan"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if (c.type in _CALLABLE and not c.called_by
                    and not c.is_entrypoint and not c.is_exported):
                out.append(RawGap(
                    type=GapType.ORPHAN,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` may be dead code",
                    detail="No resolved callers, not exported, not an entrypoint — "
                           "possible dead code (or an unresolved dynamic call).",
                    suggestion=f"Confirm `{c.symbol_path}` is reachable; remove if unused.",
                    confidence=0.6,  # heuristic: could be a resolver miss
                    impact=0.0,
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class NoErrorHandlingDetector:
    name = "coverage.no_error_handling"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type in _CALLABLE and c.external_calls and not _TRY_RE.search(c.code):
                io = ", ".join(c.external_calls[:3])
                out.append(RawGap(
                    type=GapType.NO_ERROR_HANDLING,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` does I/O without error handling",
                    detail=f"Performs I/O-looking calls ({io}) with no try/except in scope.",
                    suggestion="Wrap the I/O in error handling or document why it can't fail.",
                    confidence=0.5,  # heuristic
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


def detectors() -> list:
    return [
        UntestedDetector(),
        UndocumentedDetector(),
        OrphanDetector(),
        NoErrorHandlingDetector(),
    ]
