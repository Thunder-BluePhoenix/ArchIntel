"""Embedding-space hole detection (docs/09 §9.3).

Detects *unknown unknowns*: concept-space regions where the query implies code should exist
but nothing in the repo is close to it.  Runs online (per query, after vector search) unlike
the offline gap store.

Two signal kinds:
  likely_absent   — best similarity is below HARD threshold → concept probably not impl'd
  underdeveloped  — best similarity is below SOFT threshold AND neighborhood is uniformly
                    weak (best ≈ mean → no chunk stands out as "the place this lives")

Thresholds default to the doc-09 §9.3.2 constants but are overridden by the per-repo
calibration stored at index time (p50 "solid hit" similarity for this embedding model).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HoleSignal:
    kind: str           # "likely_absent" | "underdeveloped"
    best_sim: float
    mean_sim: float
    confidence: str     # "high" | "medium"
    note: str = ""      # rendered RETRIEVAL CONFIDENCE NOTE for prompt injection


# doc-09 §9.3.2 default thresholds (model-independent; overridden by calibration)
_DEFAULT_HARD = 0.30
_DEFAULT_SOFT = 0.42
_FLATNESS_EPS = 0.05


def detect_hole(
    seeds: list[dict],
    *,
    hard_threshold: float = _DEFAULT_HARD,
    soft_threshold: float = _DEFAULT_SOFT,
    flatness_eps: float = _FLATNESS_EPS,
) -> HoleSignal | None:
    """Inspect retrieved seeds for a retrieval-confidence hole.

    seeds: list of Chroma hit dicts with a 'score' key (cosine similarity 0..1).
    Returns None if retrieval looks healthy.
    """
    if not seeds:
        return HoleSignal(
            kind="likely_absent",
            best_sim=0.0,
            mean_sim=0.0,
            confidence="high",
            note=_render_note("likely_absent", 0.0, 0.0, hard_threshold),
        )

    scores = [float(s.get("score", 0.0)) for s in seeds]
    best = max(scores)
    mean = sum(scores) / len(scores)

    if best < hard_threshold:
        return HoleSignal(
            kind="likely_absent",
            best_sim=round(best, 3),
            mean_sim=round(mean, 3),
            confidence="high",
            note=_render_note("likely_absent", best, mean, hard_threshold),
        )

    if best < soft_threshold and (best - mean) < flatness_eps:
        return HoleSignal(
            kind="underdeveloped",
            best_sim=round(best, 3),
            mean_sim=round(mean, 3),
            confidence="medium",
            note=_render_note("underdeveloped", best, mean, soft_threshold),
        )

    return None


def _render_note(kind: str, best: float, mean: float, threshold: float) -> str:
    """Build the RETRIEVAL CONFIDENCE NOTE block to inject into the LLM prompt."""
    if kind == "likely_absent":
        msg = (
            f"The closest code to this question scored only {best:.2f} similarity "
            f"(a solid match for this repo is ≥{threshold:.2f}). "
            "The concept you asked about may be underdocumented, named differently, "
            "or not implemented in this repository. Answer cautiously and say so explicitly."
        )
    else:
        msg = (
            f"The closest code scored {best:.2f} similarity (threshold ≥{threshold:.2f}) "
            f"and the neighborhood is uniformly weak (mean {mean:.2f}). "
            "This area of the codebase may be underdeveloped or rely on undocumented conventions. "
            "Answer with appropriate uncertainty."
        )
    border = "─" * 72
    return f"\n{border}\nRETRIEVAL CONFIDENCE NOTE: {msg}\n{border}\n"


def calibrate_threshold(similarities: list[float]) -> dict[str, float]:
    """Compute p50/p90 of intra-repo query/chunk similarities for threshold calibration.

    Called at index time with a sample of similarity scores.
    Returns {"p50": ..., "p90": ...} for storage on RepoRecord.
    """
    if not similarities:
        return {"p50": _DEFAULT_SOFT, "p90": _DEFAULT_SOFT + 0.1}
    s = sorted(similarities)
    n = len(s)
    p50 = s[int(n * 0.50)]
    p90 = s[min(int(n * 0.90), n - 1)]
    return {"p50": round(p50, 4), "p90": round(p90, 4)}
