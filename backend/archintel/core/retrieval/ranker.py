"""Re-rank seed + graph-expanded hits (docs/09 §9.4 step ③, docs/02 §2.4).

Merges vector seeds and graph-expanded hits into one ranked list: dedupe by chunk id
(keeping the higher score / preferring a vector seed over a graph echo), then sort by score
descending. The assembler then packs them under the token budget (context.py).
"""

from __future__ import annotations


def rank_hits(seeds: list[dict], expanded: list[dict]) -> list[dict]:
    """Combine and rank seed + expanded hits; dedupe by id (vector wins ties)."""
    merged: dict[str, dict] = {}
    for hit in seeds:
        hit.setdefault("via", "vector")
        merged[hit["id"]] = hit
    for hit in expanded:
        existing = merged.get(hit["id"])
        if existing is None:
            merged[hit["id"]] = hit
        elif hit["score"] > existing["score"] and existing.get("via") != "vector":
            merged[hit["id"]] = hit
    return sorted(merged.values(), key=lambda h: -float(h.get("score", 0.0)))
