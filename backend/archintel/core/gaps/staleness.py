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


_BUS_FACTOR_MIN_CHUNKS = 4   # only flag modules with enough chunks to matter
_ORPHAN_AGE_SECONDS = 2 * 365 * 24 * 3600   # 2 years with no touch = orphan risk


class BusFactorDetector:
    """Flag modules where a single author owns all the code — leaving a knowledge cliff."""

    name = "staleness.bus_factor_risk"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        # Group chunks by directory (module)
        by_module: dict[str, list] = {}
        for c in ctx.chunks:
            module = c.file.rsplit("/", 1)[0] if "/" in c.file else c.file
            by_module.setdefault(module, []).append(c)

        out: list[RawGap] = []
        for module, chunks in by_module.items():
            if len(chunks) < _BUS_FACTOR_MIN_CHUNKS:
                continue
            authors = {c.last_author for c in chunks if c.last_author}
            if len(authors) != 1:
                continue  # multiple authors = healthy
            sole_author = next(iter(authors))
            # Pick the highest-impact chunk as anchor
            anchor = max(chunks, key=lambda c: len(c.called_by))
            out.append(RawGap(
                type=GapType.BUS_FACTOR_RISK,
                primary_chunk_id=anchor.chunk_id,
                title=f"`{module}` has bus factor 1 (sole author: {sole_author})",
                detail=(
                    f"All {len(chunks)} chunks in `{module}` were last touched by "
                    f"a single author ({sole_author}). If they leave, this module "
                    "becomes orphaned knowledge."
                ),
                suggestion=(
                    f"Ensure another team member reviews or contributes to `{module}`. "
                    "Add documentation to reduce the knowledge concentration risk."
                ),
                confidence=0.75,
                impact=ctx.impact(anchor),
                churn_factor=ctx.churn_factor(anchor),
                evidence=[ctx.evidence_for(anchor)],
            ))
        return out


class OrphanAuthorDetector:
    """Flag high-centrality chunks not touched in 2+ years — likely forgotten/unmaintained."""

    name = "staleness.orphan_author"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        if ctx.newest_ts == 0:
            return []
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in (ChunkType.FUNCTION, ChunkType.METHOD):
                continue
            if not c.is_exported:
                continue
            if c.last_modified_ts is None:
                continue
            age = ctx.newest_ts - c.last_modified_ts
            if age < _ORPHAN_AGE_SECONDS:
                continue
            impact = len(c.called_by)
            if impact < 2:
                continue  # low-use old code is just legacy, not risky
            years = age / (365 * 24 * 3600)
            author_note = f" (last author: {c.last_author})" if c.last_author else ""
            out.append(RawGap(
                type=GapType.ORPHAN_AUTHOR,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` untouched for {years:.1f} years with {impact} callers",
                detail=(
                    f"`{c.symbol_path}` hasn't been modified in {years:.1f} years"
                    f"{author_note}, yet has {impact} active callers. "
                    "It may be functionally orphaned — no one owns it but code depends on it."
                ),
                suggestion=(
                    f"Review `{c.symbol_path}`: add an owner in CODEOWNERS, "
                    "update documentation, and verify behavior is still correct."
                ),
                confidence=0.65,
                impact=ctx.impact(c),
                recency_factor=_recency_factor(age),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


_VELOCITY_SLOWDOWN_MIN_CHURN = 8    # min total commits before we check velocity
_VELOCITY_SLOWDOWN_IDLE_DAYS = 120  # idle threshold relative to repo newest_ts


class RevertRiskDetector:
    """Flag chunks in files that have appeared in git revert commits — historically unstable."""

    name = "staleness.revert_risk"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        if not ctx.reverted_files:
            return []
        out: list[RawGap] = []
        seen_files: set[str] = set()
        for c in ctx.chunks:
            if c.file not in ctx.reverted_files or c.file in seen_files:
                continue
            seen_files.add(c.file)
            # Use highest-impact chunk in the file as anchor
            file_chunks = [x for x in ctx.chunks if x.file == c.file]
            anchor = max(file_chunks, key=lambda x: ctx.impact(x))
            out.append(RawGap(
                type=GapType.REVERT_RISK,
                primary_chunk_id=anchor.chunk_id,
                title=f"`{c.file}` appears in a git revert commit",
                detail=(
                    f"`{c.file}` was touched by one or more revert commits in git history. "
                    "Files that get reverted often carry latent instability or conflicting "
                    "ownership — future changes here carry higher risk."
                ),
                suggestion=(
                    f"Review the revert history for `{c.file}`, understand why it was "
                    "reverted, and ensure the current state is intentional."
                ),
                confidence=0.65,
                impact=ctx.impact(anchor),
                churn_factor=ctx.churn_factor(anchor),
                evidence=[ctx.evidence_for(anchor)],
            ))
        return out


class VelocitySlowdownDetector:
    """Flag high-churn files that have gone idle — momentum has stopped, risk of rot."""

    name = "staleness.velocity_slowdown"
    family = GapFamily.STALENESS
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        if ctx.newest_ts == 0:
            return []
        idle_cutoff = ctx.newest_ts - _VELOCITY_SLOWDOWN_IDLE_DAYS * 86400
        out: list[RawGap] = []
        seen_files: set[str] = set()
        for c in ctx.chunks:
            if c.file in seen_files:
                continue
            if (c.churn_count or 0) < _VELOCITY_SLOWDOWN_MIN_CHURN:
                continue
            if c.last_modified_ts is None or c.last_modified_ts > idle_cutoff:
                continue
            seen_files.add(c.file)
            idle_days = (ctx.newest_ts - c.last_modified_ts) // 86400
            file_chunks = [x for x in ctx.chunks if x.file == c.file]
            anchor = max(file_chunks, key=lambda x: ctx.impact(x))
            out.append(RawGap(
                type=GapType.VELOCITY_SLOWDOWN,
                primary_chunk_id=anchor.chunk_id,
                title=f"`{c.file}` had {c.churn_count} commits but has been idle {idle_days}d",
                detail=(
                    f"`{c.file}` was actively developed ({c.churn_count} commits) "
                    f"but hasn't been touched in {idle_days} days. "
                    "High historical churn followed by sudden silence often indicates "
                    "an abandoned refactor, a blocked dependency, or ownership loss."
                ),
                suggestion=(
                    f"Review `{c.file}` to confirm it is intentionally stable, "
                    "or check whether planned work on it stalled."
                ),
                confidence=0.55,
                impact=ctx.impact(anchor),
                recency_factor=_recency_factor(
                    ctx.newest_ts - (c.last_modified_ts or ctx.newest_ts)
                ),
                churn_factor=ctx.churn_factor(anchor),
                evidence=[ctx.evidence_for(anchor)],
            ))
        return out


def detectors() -> list:
    return [
        StaleNeighborhoodDetector(),
        StaleDocDetector(),
        StaleTestDetector(),
        BusFactorDetector(),
        OrphanAuthorDetector(),
        RevertRiskDetector(),
        VelocitySlowdownDetector(),
    ]
