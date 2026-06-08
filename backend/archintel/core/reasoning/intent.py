"""Query intent classification (docs/09 §9.1).

Decides whether a chat query is factual / relational / gap-shaped, and whether to inject
gap context. Combines a keyword/lexical signal (the zero-cost default, docs/09 §9.1.2) with
an optional **embedding-prototype** signal: when an embedder is supplied, the query is
compared to canonical gap phrasings per family, catching paraphrases the lexicon misses
(`gap_shaped = max(kw, EMB_WEIGHT·emb)`). The adjacency gate (docs/09 §9.1.4) is applied
separately by the chat orchestrator once retrieval results are known.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from archintel.core.models.gap import GapFamily
from archintel.core.providers.base import EmbeddingProvider

GAP_INJECT_THRESHOLD = 0.50      # ≥ → inject, high confidence
GAP_INJECT_SOFT_THRESHOLD = 0.30  # soft..hard → inject, low confidence
EMB_WEIGHT = 0.85                 # weight on the embedding-prototype signal (docs/09 §9.1.2)
EMB_FAMILY_THRESHOLD = 0.55       # prototype cosine to count a family as implicated

# Canonical gap phrasings per family — embedded once per embedder to score paraphrases.
_FAMILY_PROTOTYPES: dict[GapFamily, list[str]] = {
    GapFamily.COVERAGE: [
        "which functions have no tests", "what code is untested",
        "code not exercised by the test suite", "parts without test coverage",
        "undocumented public api", "dead or unused code",
    ],
    GapFamily.CONSISTENCY: [
        "documentation that disagrees with the code", "inconsistent or drifted docstrings",
        "signatures that no longer match",
    ],
    GapFamily.STALENESS: [
        "outdated or stale documentation", "code that is out of date",
        "stale tests that lag the code",
    ],
}
# Cache of prototype vectors keyed by embedder name (avoids re-embedding every query).
_PROTO_CACHE: dict[str, dict[GapFamily, list[list[float]]]] = {}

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


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _prototypes(embedder: EmbeddingProvider) -> dict[GapFamily, list[list[float]]]:
    """Embed (once per embedder) the canonical gap phrasings for each family."""
    cached = _PROTO_CACHE.get(embedder.name)
    if cached is not None:
        return cached
    built: dict[GapFamily, list[list[float]]] = {}
    for fam, phrases in _FAMILY_PROTOTYPES.items():
        built[fam] = embedder.embed(phrases)
    _PROTO_CACHE[embedder.name] = built
    return built


def classify(query: str, embedder: EmbeddingProvider | None = None) -> QueryIntent:
    """Classify a query's intent (docs/09 §9.1.2–9.1.3).

    Lexical signal always; embedding-prototype signal added when `embedder` is given.
    """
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

    # ── embedding-prototype signal (optional) ──
    emb_score = 0.0
    if embedder is not None:
        try:
            qv = embedder.embed([query])[0]
            for fam, vecs in _prototypes(embedder).items():
                best = max((_cosine(qv, v) for v in vecs), default=0.0)
                if best >= EMB_FAMILY_THRESHOLD:
                    emb_score = max(emb_score, best)
                    if fam not in families:
                        families.append(fam)
                        signals.append(f"~{fam.value}")
        except Exception:  # noqa: BLE001 - embedding is a best-effort booster
            emb_score = 0.0

    gap_shaped = max(kw_score, EMB_WEIGHT * emb_score)

    relational = 1.0 if any(rx.search(q) for rx in _RELATIONAL_RES) else 0.2
    factual = 0.9 if gap_shaped < GAP_INJECT_SOFT_THRESHOLD else 0.3

    if gap_shaped >= GAP_INJECT_THRESHOLD:
        inject, conf = True, "high"
    elif gap_shaped >= GAP_INJECT_SOFT_THRESHOLD:
        inject, conf = True, "low"
    else:
        inject, conf = False, "low"  # adjacency gate may still flip this on (orchestrator)

    return QueryIntent(
        factual=factual, relational=relational, gap_shaped=round(gap_shaped, 4),
        gap_families=families, inject_gaps=inject, gap_confidence=conf, signals=signals,
    )
