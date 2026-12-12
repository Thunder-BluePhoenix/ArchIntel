"""Gap runner (docs/06 §6.5): run all detectors over a repo, score, dedupe, return ranked Gaps."""

from __future__ import annotations

import os

from archintel.core.gaps import consistency, coverage, infrastructure, optimization, staleness
from archintel.core.gaps.base import GapContext, GapDetector
from archintel.core.gaps.scorer import finalize
from archintel.core.models.chunk import Chunk
from archintel.core.models.gap import Gap

# Keyword/regex heuristics that measured ~0% precision on a real repo (bench/flask.labels.csv,
# 2026-12-13): they fire on `dict.get`, non-routes, docstring lines, same-named overrides.
# Off by default; set GAP_EXPERIMENTAL_DETECTORS=1 to include them.
EXPERIMENTAL = frozenset({
    "coverage.no_error_handling", "coverage.rate_limit_missing", "coverage.missing_rollback",
    "coverage.feature_flag_dead",
    "consistency.inconsistent_api_naming",
    # 0/30 on flask+requests+httpx docs: flags changelog history, attributes, env vars, stdlib
    "consistency.doc_code_drift",
    # 3/29 real on flask+requests+httpx (httpx enforces 100% coverage, yet 10 findings):
    # static reachability can't follow framework dispatch (test_client -> wsgi_app ->
    # full_dispatch_request). Needs measured coverage, not a call graph.
    "coverage.untested",
    # 0/6: regex patterns (sha1 for RFC-mandated digest auth, "password" kwarg, ...)
    "optimization.security_pattern",
    "optimization.god_function", "optimization.nplus1_query", "optimization.sync_in_async",
    "optimization.missing_pagination", "optimization.deep_nesting",
    "optimization.duplicate_logic", "optimization.missing_cache",
    "optimization.missing_idempotency",
    "infrastructure.auth_missing", "infrastructure.missing_health_check",
    "infrastructure.missing_logging", "infrastructure.missing_migration",
    "staleness.bus_factor_risk", "staleness.orphan_author", "staleness.velocity_slowdown",
})


def experimental_enabled() -> bool:
    return os.environ.get("GAP_EXPERIMENTAL_DETECTORS", "").lower() in ("1", "true", "yes")


def default_detectors(include_experimental: bool | None = None) -> list[GapDetector]:
    """The precision-vetted detector set (plus experimental heuristics if enabled)."""
    if include_experimental is None:
        include_experimental = experimental_enabled()
    every = [
        *coverage.detectors(),
        *consistency.detectors(),
        *staleness.detectors(),
        *optimization.detectors(),
        *infrastructure.detectors(),
    ]
    return [d for d in every if include_experimental or d.name not in EXPERIMENTAL]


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
        if det.family.value == "staleness" and not ctx.history_available:
            continue  # shallow clone: one commit per file → staleness/authorship is noise
        for raw in det.detect(ctx):
            raws.append((raw, det.name, det.version))
    gaps = finalize(repo_id, raws, prior_first_seen=prior_first_seen)
    # Dedupe by gap_id (type + primary chunk + version), keep highest score.
    best: dict[str, Gap] = {}
    for g in gaps:
        if g.gap_id not in best or g.score > best[g.gap_id].score:
            best[g.gap_id] = g
    return sorted(best.values(), key=lambda g: -g.score)
