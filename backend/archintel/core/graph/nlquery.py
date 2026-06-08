"""Natural-language graph queries (docs/19): translate a question into graph params.

Classifies the intent (DEPENDENCY/CALLEES/CENTRALITY/SUBGRAPH/FULL), extracts a focus hub
by name-overlap × centrality, and infers direction/depth. Low focus confidence returns the
interpretation for confirmation rather than blindly executing (docs/19 §19.5).
"""

from __future__ import annotations

import re
from typing import Literal, cast

from archintel.core.models.graph import GraphQueryInterpretation

Intent = Literal["DEPENDENCY", "CALLEES", "CENTRALITY", "SUBGRAPH", "FULL"]
Direction = Literal["in", "out", "both"]
FOCUS_CONFIDENCE_FLOOR = 0.30

_STOP = {
    "what", "which", "who", "does", "do", "is", "are", "the", "a", "an", "of", "to", "on",
    "in", "for", "and", "or", "how", "show", "me", "that", "this", "with", "from", "by",
    "depends", "depend", "call", "calls", "calling", "called", "uses", "use", "function",
    "functions", "module", "modules", "code", "graph", "all", "most", "important", "central",
}

_INTENT_RULES = [
    ("DEPENDENCY", ("depend on", "depends on", "who calls", "callers of", "uses ", "impact",
                    "affected by", "what relies")),
    ("CALLEES", ("what does", "callees", "downstream of", "does it call", "calls out")),
    ("CENTRALITY", ("most central", "most important", "core ", "key components", "hubs",
                    "central", "biggest")),
    ("SUBGRAPH", ("around", "related to", "neighborhood", "connected to", "near ")),
    ("FULL", ("overview", "architecture", "whole", "entire", "structure", "high level",
              "map of")),
]


def _classify_intent(q: str) -> Intent:
    for intent, phrases in _INTENT_RULES:
        if any(p in q for p in phrases):
            return cast(Intent, intent)
    return "SUBGRAPH"  # default: a neighborhood around the focus


def _direction(intent: str) -> Direction:
    return cast(Direction, {"DEPENDENCY": "in", "CALLEES": "out"}.get(intent, "both"))


def _depth(q: str) -> int:
    if any(w in q for w in ("direct", "directly", "immediate")):
        return 1
    if any(w in q for w in ("transitive", "deep", "all the way", "everything that")):
        return 3
    return 2


def _tokens(q: str) -> list[str]:
    return [t for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]+", q.lower())
            if t not in _STOP and len(t) > 2]


def _focus_candidates(tokens: list[str], nodes: list[dict]) -> list[tuple[str, float]]:
    """Score each node by token overlap with its name/symbol × (0.5 + centrality)."""
    scored: list[tuple[str, float]] = []
    for n in nodes:
        name = (n.get("name") or "").lower()
        sym = (n.get("symbol_path") or "").lower()
        overlap = 0.0
        for t in tokens:
            if t == name:
                overlap += 1.0
            elif t in name or name in t:
                overlap += 0.6
            elif t in sym:
                overlap += 0.3
        if overlap > 0:
            cent = float(n.get("centrality", 0.0) or 0.0)
            scored.append((n.get("symbol_path", n.get("name", "")), overlap * (0.5 + cent)))
    scored.sort(key=lambda x: -x[1])
    return scored


def interpret(question: str, nodes: list[dict]) -> GraphQueryInterpretation:
    q = question.lower()
    intent = _classify_intent(q)
    direction = _direction(intent)
    depth = _depth(q)

    if intent in ("CENTRALITY", "FULL"):
        return GraphQueryInterpretation(
            intent=intent, focus=None, direction="both", depth=depth,
            level=("module" if intent == "FULL" else "symbol"), confidence=0.9,
        )

    candidates = _focus_candidates(_tokens(q), nodes)
    if not candidates:
        return GraphQueryInterpretation(
            intent=intent, focus=None, direction=direction, depth=depth, level="symbol",
            confidence=0.0, needs_confirmation=True,
        )
    top_sym, top_score = candidates[0]
    runner = candidates[1][1] if len(candidates) > 1 else 0.0
    # confidence: margin of the top candidate over the next, normalized
    confidence = round(min(1.0, top_score / (top_score + runner + 1e-6)), 3)
    return GraphQueryInterpretation(
        intent=intent, focus=top_sym, direction=direction, depth=depth, level="symbol",
        confidence=confidence,
        alternatives=[s for s, _ in candidates[1:4]],
        needs_confirmation=confidence < FOCUS_CONFIDENCE_FLOOR,
    )
