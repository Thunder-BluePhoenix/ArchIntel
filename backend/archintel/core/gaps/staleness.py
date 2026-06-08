"""Staleness detectors (docs/06 §6.5): out of date relative to the neighborhood.

stale_neighborhood (code unchanged while its call-graph neighbors churned) · stale_doc
(a doc older than the code it sits beside). Both need commit timestamps; chunks without
`last_modified_ts` are skipped (degrades gracefully, docs/26 §2j). stale_test is a later add.
"""

from __future__ import annotations

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

STALE_SECONDS = 90 * 24 * 3600        # 90 days
_RECENCY_CAP = 2 * STALE_SECONDS      # delta at/above which recency_factor saturates to 1


def _recency_factor(delta_seconds: int) -> float:
    return round(max(0.0, min(1.0, delta_seconds / _RECENCY_CAP)), 4)


class StaleNeighborhoodDetector:
    name = "staleness.stale_neighborhood"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.last_modified_ts is None or c.type not in (ChunkType.FUNCTION, ChunkType.METHOD):
                continue
            neighbor_ids = set(c.calls_out) | set(c.called_by)
            neighbor_ts: list[int] = [
                ts
                for n in neighbor_ids
                if n in ctx.by_id and (ts := ctx.by_id[n].last_modified_ts) is not None
            ]
            if not neighbor_ts:
                continue
            delta = max(neighbor_ts) - c.last_modified_ts
            if delta > STALE_SECONDS:
                out.append(RawGap(
                    type=GapType.STALE_NEIGHBORHOOD,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` is stale relative to its callers/callees",
                    detail=(f"Unchanged for ~{delta // 86400}d while its call-graph neighbors "
                            "changed much more recently — candidate for rot or hidden coupling."),
                    suggestion=f"Review whether `{c.symbol_path}` still matches its neighbors.",
                    confidence=0.5,
                    impact=ctx.impact(c),
                    recency_factor=_recency_factor(delta),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class StaleDocDetector:
    name = "staleness.stale_doc"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.DOC or c.last_modified_ts is None or ctx.newest_ts == 0:
                continue
            delta = ctx.newest_ts - c.last_modified_ts
            if delta > STALE_SECONDS:
                out.append(RawGap(
                    type=GapType.STALE_DOC,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.file}` documentation may be stale",
                    detail=(f"Last changed ~{delta // 86400}d before the newest code in the repo — "
                            "the behavior it describes may have moved on."),
                    suggestion=f"Re-check {c.file} against current code.",
                    confidence=0.4,  # heuristic
                    impact=0.0,
                    recency_factor=_recency_factor(delta),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class StaleTestDetector:
    name = "staleness.stale_test"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """A TEST chunk last changed long before the code it exercises (docs/06 §6.5)."""
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.TEST or c.last_modified_ts is None:
                continue
            tested_ts = [
                ts
                for cid in c.calls_out
                if cid in ctx.by_id and (ts := ctx.by_id[cid].last_modified_ts) is not None
            ]
            if not tested_ts:
                continue
            delta = max(tested_ts) - c.last_modified_ts
            if delta > STALE_SECONDS:
                out.append(RawGap(
                    type=GapType.STALE_TEST,
                    primary_chunk_id=c.chunk_id,
                    title=f"Test `{c.name}` is stale relative to the code it tests",
                    detail=(f"Last changed ~{delta // 86400}d before the code under test — "
                            "the test may no longer reflect current behavior."),
                    suggestion=f"Review `{c.symbol_path}` against the code it exercises.",
                    confidence=0.5,
                    impact=0.0,
                    recency_factor=_recency_factor(delta),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


def detectors() -> list:
    return [StaleNeighborhoodDetector(), StaleDocDetector(), StaleTestDetector()]
