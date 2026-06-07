"""Query intent classification (docs/09 §9.1).

Decides whether a chat query is factual / relational / gap-shaped, and whether to inject
gap context. Phase 3 uses the keyword/lexical signal (the default, zero-cost path in
docs/09 §9.1.2); embedding-prototype signals + the optional LLM classifier are a later add.
The adjacency gate (docs/09 §9.1.4) is applied separately by the chat orchestrator once
retrieval results are known.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from archintel.core.models.gap import GapFamily

GAP_INJECT_THRESHOLD = 0.50      # ≥ → inject, high confidence
GAP_INJECT_SOFT_THRESHOLD = 0.30  # soft..hard → inject, low confidence

# Trigger term → implicated family, with a per-term weight. Strong unambiguous phrases ~1.0;
# polysemous single words ~0.4 (docs/09 §9.1.2). Phrases are matched before bare words.
_GAP_TERMS: list[tuple[str, GapFamily, float]] = [
    ("no test", GapFamily.COVERAGE, 1.0),
    ("not tested", GapFamily.COVERAGE, 1.0),
    ("missing test", GapFamily.COVERAGE, 1.0),
    ("untested", GapFamily.COVERAGE, 1.0),
    ("test coverage", GapFamily.COVERAGE, 0.9),
    ("coverage", GapFamily.COVERAGE, 0.6),
    ("undocumented", GapFamily.COVERAGE, 1.0),
    ("no docs", GapFamily.COVERAGE, 0.9),
    ("not documented", GapFamily.COVERAGE, 0.9),
    ("dead code", GapFamily.COVERAGE, 1.0),
    ("never called", GapFamily.COVERAGE, 1.0),
    ("not called", GapFamily.COVERAGE, 0.8),
    ("unused", GapFamily.COVERAGE, 0.7),
    ("orphan", GapFamily.COVERAGE, 0.9),
    ("missing", GapFamily.COVERAGE, 0.4),
    ("inconsistent", GapFamily.CONSISTENCY, 0.9),
    ("drift", GapFamily.CONSISTENCY, 0.9),
    ("mismatch", GapFamily.CONSISTENCY, 0.8),
    ("docstring wrong", GapFamily.CONSISTENCY, 0.9),
    ("out of sync", GapFamily.CONSISTENCY, 0.8),
    ("broken", GapFamily.CONSISTENCY, 0.4),
    ("deprecated", GapFamily.CONSISTENCY, 0.6),
    ("stale", GapFamily.STALENESS, 0.9),
    ("outdated", GapFamily.STALENESS, 0.9),
    ("out of date", GapFamily.STALENESS, 0.9),
    ("not updated", GapFamily.STALENESS, 0.7),
    ("old", GapFamily.STALENESS, 0.4),
]

_RELATIONAL_RES = [
    re.compile(r"\bdepend(s|ed|encies)?\s+on\b"),
    re.compile(r"\bwhat\s+calls\b"),
    re.compile(r"\bcallers?\s+of\b"),
    re.compile(r"\bwho\s+(calls|uses)\b"),
    re.compile(r"\bwhat\s+does\s+\w+\s+call\b"),
    re.compile(r"\brelies?\s+on\b"),
]


@dataclass
class QueryIntent:
    factual: float
    relational: float
    gap_shaped: float
    gap_families: list[GapFamily] = field(default_factory=list)
    inject_gaps: bool = False
    gap_confidence: str = "high"  # "high" | "low"
    signals: list[str] = field(default_factory=list)


def classify(query: str) -> QueryIntent:
    """Classify a query's intent from lexical signals (docs/09 §9.1.2–9.1.3)."""
    q = query.lower()

    matched: list[tuple[str, GapFamily, float]] = [
        (term, fam, w) for term, fam, w in _GAP_TERMS if term in q
    ]
    if matched:
        kw_score = max(w for _, _, w in matched)
        kw_score = min(1.0, kw_score + 0.15 * (len({t for t, _, _ in matched}) - 1))
    else:
        kw_score = 0.0
    families = list(dict.fromkeys(fam for _, fam, _ in matched))
    signals = [t for t, _, _ in matched]

    relational = 1.0 if any(rx.search(q) for rx in _RELATIONAL_RES) else 0.2
    factual = 0.9 if kw_score < GAP_INJECT_SOFT_THRESHOLD else 0.3

    if kw_score >= GAP_INJECT_THRESHOLD:
        inject, conf = True, "high"
    elif kw_score >= GAP_INJECT_SOFT_THRESHOLD:
        inject, conf = True, "low"
    else:
        inject, conf = False, "low"  # adjacency gate may still flip this on (orchestrator)

    return QueryIntent(
        factual=factual, relational=relational, gap_shaped=kw_score,
        gap_families=families, inject_gaps=inject, gap_confidence=conf, signals=signals,
    )
