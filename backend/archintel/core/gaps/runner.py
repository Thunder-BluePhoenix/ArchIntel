"""Gap runner (docs/06 §6.5): run all detectors over a repo, score, dedupe, return ranked Gaps."""

from __future__ import annotations

from archintel.core.gaps import consistency, coverage, staleness
from archintel.core.gaps.base import GapContext, GapDetector
from archintel.core.gaps.scorer import finalize
from archintel.core.models.chunk import Chunk
from archintel.core.models.gap import Gap


def default_detectors() -> list[GapDetector]:
    """The full Phase-3 detector set across all three families."""
    return [*coverage.detectors(), *consistency.detectors(), *staleness.detectors()]


def run_detectors(
    repo_id: str, chunks: list[Chunk], detectors: list[GapDetector] | None = None
) -> list[Gap]:
    """Run detectors over the repo's chunks → ranked, scored, deduped Gaps."""
    dets = detectors if detectors is not None else default_detectors()
    ctx = GapContext.build(repo_id, chunks)
    raws: list[tuple] = []
    for det in dets:
        for raw in det.detect(ctx):
            raws.append((raw, det.name, det.version))
    gaps = finalize(repo_id, raws)
    # Dedupe by gap_id (type + primary chunk + version), keep highest score.
    best: dict[str, Gap] = {}
    for g in gaps:
        if g.gap_id not in best or g.score > best[g.gap_id].score:
            best[g.gap_id] = g
    return sorted(best.values(), key=lambda g: -g.score)
