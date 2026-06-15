"""Gap scoring + severity bucketing (docs/02 §2.3.4, docs/06 §6.5).

Combines a RawGap's components into a 0..1 score and a Severity. Exported, high-impact code
pushes severity up. `type_weight` reflects how actionable/serious a gap type is; heuristic
types are weighted lower (and detectors give them lower confidence).

churn_factor: a post-scoring multiplier. High-churn code with a gap is more urgent because
the gap is exposed to more change surface — scale base score up by up to 40%.
"""

from __future__ import annotations

import hashlib
import time

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.gap import Gap, GapType, Severity

# Per-type weight (docs/24 §3 step 6). Exact detectors > heuristic detectors.
TYPE_WEIGHTS: dict[GapType, float] = {
    GapType.UNTESTED: 0.9,
    GapType.UNDOCUMENTED: 0.7,
    GapType.ORPHAN: 0.5,
    GapType.NO_ERROR_HANDLING: 0.5,
    GapType.DOCSTRING_DRIFT: 0.75,
    GapType.DOC_CODE_DRIFT: 0.65,
    GapType.TEST_CODE_DRIFT: 0.6,
    GapType.CONTRACT_DRIFT: 0.65,
    GapType.STALE_DOC: 0.55,
    GapType.STALE_NEIGHBORHOOD: 0.45,
    GapType.STALE_TEST: 0.5,
    # coverage additions
    GapType.FEATURE_FLAG_DEAD: 0.45,
    GapType.UNUSED_IMPORT: 0.35,
    GapType.RATE_LIMIT_MISSING: 0.75,
    GapType.MISSING_ROLLBACK: 0.80,
    GapType.ALWAYS_PASSING_TEST: 0.70,
    GapType.UNREAD_CONFIG_KEY: 0.40,
    GapType.SHADOW_IMPORT: 0.55,
    # staleness additions
    GapType.BUS_FACTOR_RISK: 0.70,
    GapType.ORPHAN_AUTHOR: 0.55,
    GapType.REVERT_RISK: 0.65,
    GapType.VELOCITY_SLOWDOWN: 0.50,
    # infrastructure additions
    GapType.MISSING_MIGRATION: 0.80,
    # consistency additions
    GapType.INCONSISTENT_API_NAMING: 0.55,
    # infrastructure
    GapType.AUTH_MISSING: 0.95,
    GapType.MISSING_HEALTH_CHECK: 0.65,
    GapType.MISSING_LOGGING: 0.55,
    GapType.ENV_VAR_UNDOCUMENTED: 0.60,
    # optimization layer
    GapType.SECURITY_PATTERN: 0.95,
    GapType.NPLUS1_QUERY: 0.80,
    GapType.SYNC_IN_ASYNC: 0.75,
    GapType.GOD_FUNCTION: 0.60,
    GapType.MISSING_PAGINATION: 0.65,
    GapType.DEEP_NESTING: 0.55,
    GapType.DUPLICATE_LOGIC: 0.60,
    GapType.MISSING_CACHE: 0.65,
    GapType.MISSING_IDEMPOTENCY: 0.70,
}

# Score = weighted blend of type weight, impact (centrality), recency, detector confidence.
W_TYPE, W_IMPACT, W_RECENCY, W_CONF = 0.30, 0.30, 0.15, 0.25
# Churn boost: multiply final score by (1 + CHURN_BOOST_MAX * churn_factor).
# A file touched 50+ times with a gap is more urgent than one touched once.
CHURN_BOOST_MAX = 0.40


def score(raw: RawGap) -> float:
    """Combine RawGap components into a 0..1 score, boosted by churn frequency."""
    tw = TYPE_WEIGHTS.get(raw.type, 0.5)
    base = (
        W_TYPE * tw
        + W_IMPACT * raw.impact
        + W_RECENCY * raw.recency_factor
        + W_CONF * raw.confidence
    )
    # Churn multiplier: high-churn files with gaps are more urgent
    boosted = base * (1.0 + CHURN_BOOST_MAX * raw.churn_factor)
    return round(max(0.0, min(1.0, boosted)), 4)


def bucket_severity(s: float) -> Severity:
    """Map a score to a severity bucket."""
    if s >= 0.80:
        return Severity.CRITICAL
    if s >= 0.65:
        return Severity.HIGH
    if s >= 0.45:
        return Severity.MEDIUM
    if s >= 0.25:
        return Severity.LOW
    return Severity.INFO


def _gap_id(repo_id: str, raw: RawGap, detector_version: int) -> str:
    """Stable id keyed by (type, primary chunk, detector version) for dedupe."""
    key = f"{repo_id}:{raw.type.value}:{raw.primary_chunk_id}:{detector_version}"
    return "g_" + hashlib.sha256(key.encode()).hexdigest()[:12]


def to_gap(
    repo_id: str, raw: RawGap, detector: str, version: int, *,
    now: int | None = None,
    first_seen_at: int | None = None,
) -> Gap:
    """Finalize a RawGap into a scored, severity-bucketed Gap."""
    s = score(raw)
    ts = now if now is not None else int(time.time())
    return Gap(
        gap_id=_gap_id(repo_id, raw, version),
        repo_id=repo_id,
        type=raw.type,
        family=raw.family,
        severity=bucket_severity(s),
        score=s,
        title=raw.title,
        detail=raw.detail,
        suggestion=raw.suggestion,
        primary_chunk_id=raw.primary_chunk_id,
        evidence=raw.evidence,
        type_weight=TYPE_WEIGHTS.get(raw.type, 0.5),
        impact=raw.impact,
        recency_factor=raw.recency_factor,
        confidence=raw.confidence,
        detector=detector,
        detector_version=version,
        detected_at=ts,
        first_seen_at=first_seen_at if first_seen_at is not None else ts,
    )


def finalize(
    repo_id: str,
    raws: list[tuple[RawGap, str, int]],
    *,
    prior_first_seen: dict[str, int] | None = None,
) -> list[Gap]:
    """Turn (raw, detector_name, version) tuples into ranked Gaps.

    `prior_first_seen` maps gap_id → original first_seen_at so persistent gaps keep their age.
    """
    prior = prior_first_seen or {}
    now = int(time.time())
    gaps = [
        to_gap(
            repo_id, raw, name, ver,
            now=now,
            first_seen_at=prior.get(_gap_id(repo_id, raw, ver)),
        )
        for raw, name, ver in raws
    ]
    return sorted(gaps, key=lambda g: -g.score)


# Re-export so detectors can compute impact without importing base separately.
__all__ = ["score", "bucket_severity", "to_gap", "finalize", "TYPE_WEIGHTS", "GapContext"]
