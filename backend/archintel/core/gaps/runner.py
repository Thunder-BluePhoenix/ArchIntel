"""Gap runner (docs/06 §6.5): run all detectors over a repo, score, dedupe, return ranked Gaps."""

from __future__ import annotations

from archintel.core.gaps import consistency, coverage, infrastructure, optimization, staleness
from archintel.core.gaps.base import GapContext, GapDetector
from archintel.core.gaps.scorer import finalize
from archintel.core.models.chunk import Chunk
from archintel.core.models.gap import Gap


def default_detectors() -> list[GapDetector]:
    """The full detector set across all four families."""
    return [
        *coverage.detectors(),
        *consistency.detectors(),
        *staleness.detectors(),
        *optimization.detectors(),
        *infrastructure.detectors(),
    ]


def run_detectors(
    repo_id: str,
    chunks: list[Chunk],
    detectors: list[GapDetector] | None = None,
    prior_first_seen: dict[str, int] | None = None,
    reverted_files: frozenset[str] | None = None,
) -> list[Gap]:
    """Run detectors over the repo's chunks → ranked, scored, deduped Gaps.

    `prior_first_seen` maps gap_id → original first_seen_at so persistent gaps keep their age.
    `reverted_files` is the set of files appearing in revert commits — passed to GapContext.
    """
    dets = detectors if detectors is not None else default_detectors()
    ctx = GapContext.build(repo_id, chunks, reverted_files=reverted_files)
    raws: list[tuple] = []
    for det in dets:
        for raw in det.detect(ctx):
            raws.append((raw, det.name, det.version))
    gaps = finalize(repo_id, raws, prior_first_seen=prior_first_seen)
    # Dedupe by gap_id (type + primary chunk + version), keep highest score.
    best: dict[str, Gap] = {}
    for g in gaps:
        if g.gap_id not in best or g.score > best[g.gap_id].score:
            best[g.gap_id] = g
    return sorted(best.values(), key=lambda g: -g.score)
