"""Gap selection + prompt rendering for chat injection (docs/09 §9.2, §9.1.4).

Given the retrieved chunk ids and the query intent, decide which gaps (if any) to inject,
rank them (query-aware: offline score + adjacency bonus), cap by confidence, and render the
GAP CONTEXT block in the doc-25 §4.2 format. The adjacency gate (docs/09 §9.1.4) lets a
surface-factual query still surface gaps that sit on the code it retrieved.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archintel.core.graph.store import GraphStore
from archintel.core.models.chat import Citation
from archintel.core.models.gap import Gap, Severity
from archintel.core.reasoning.intent import GAP_INJECT_THRESHOLD, QueryIntent
from archintel.core.retrieval.context import render_block
from archintel.core.store.chroma import ChromaStore
from archintel.core.store.gapstore import GapStore

CAP_HIGH = 5
CAP_LOW = 3
ADJACENCY_DENSITY = 0.30
HALO_MAX_NODES = 8  # total gap-adjacent caller chunks pulled into context (docs/09 §9.6)
_SEV_RANK = {
    Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2,
    Severity.HIGH: 3, Severity.CRITICAL: 4,
}


@dataclass
class GapInjection:
    block: str = ""
    citations: list[Citation] = field(default_factory=list)
    gap_ids: list[str] = field(default_factory=list)
    confidence: str | None = None  # None = nothing injected


def select_gaps(
    gap_store: GapStore, repo_id: str, retrieved_ids: list[str], intent: QueryIntent
) -> tuple[list[Gap], str | None]:
    """Pick gaps to inject + the confidence label, or ([], None) to inject nothing."""
    retrieved = set(retrieved_ids)
    adjacency = gap_store.gaps_for_chunks(repo_id, retrieved)

    if intent.inject_gaps:
        confidence = intent.gap_confidence
        pool: list[Gap] = list(adjacency)
        if intent.gap_shaped >= GAP_INJECT_THRESHOLD:
            families = intent.gap_families or [None]  # type: ignore[list-item]
            for fam in families:
                page = gap_store.query(
                    repo_id, family=fam.value if fam else None, limit=20, sort="score"
                )
                pool.extend(page.gaps)
    else:
        # adjacency gate (docs/09 §9.1.4)
        if not retrieved_ids:
            return [], None
        gapped = {g.primary_chunk_id for g in adjacency} & retrieved
        density = len(gapped) / len(retrieved_ids)
        max_sev = max((_SEV_RANK[g.severity] for g in adjacency), default=-1)
        if density >= ADJACENCY_DENSITY and max_sev >= _SEV_RANK[Severity.MEDIUM]:
            confidence, pool = "low", list(adjacency)
        else:
            return [], None

    def gap_rank(g: Gap) -> float:
        adjacency_bonus = 0.2 if g.primary_chunk_id in retrieved else 0.0
        return 0.5 * g.score + adjacency_bonus

    seen: set[str] = set()
    ranked: list[Gap] = []
    for g in sorted(pool, key=lambda g: -gap_rank(g)):
        if g.gap_id in seen:
            continue
        seen.add(g.gap_id)
        ranked.append(g)
    cap = CAP_HIGH if confidence == "high" else CAP_LOW
    return ranked[:cap], confidence


def render(gaps: list[Gap], confidence: str | None) -> GapInjection:
    """Render selected gaps into the GAP CONTEXT prompt block + via=gap citations."""
    if not gaps or confidence is None:
        return GapInjection()

    low = confidence == "low"
    header = (
        "──────────────── GAP CONTEXT (possibly-relevant — volunteered) ────────────────"
        if low else
        "────────────────────────── GAP CONTEXT (absence signals) ──────────────────────────"
    )
    lines = [
        header,
        "These are findings from static analysis, NOT retrieved code. Each is something",
        "missing, untested, inconsistent, or stale.",
        "",
    ]
    citations: list[Citation] = []
    for g in gaps:
        prefix = "[low-confidence] " if low else ""
        ev = g.evidence[0] if g.evidence else None
        loc = f"{ev.file}:{ev.start_line}-{ev.end_line}" if ev else "(unknown)"
        lines.append(
            f"{prefix}[{g.family.value.upper()} · {g.severity.value.upper()} · score {g.score:.2f}]"
            f"  {g.title}"
        )
        lines.append(f"  file   : {loc}")
        lines.append(f"  finding: {g.detail}")
        if g.suggestion:
            lines.append(f"  suggest: {g.suggestion}")
        lines.append("")
        if ev:
            citations.append(Citation(
                chunk_id=ev.chunk_id, file=ev.file, start_line=ev.start_line,
                end_line=ev.end_line, symbol_path=g.title, score=round(g.score, 4), via="gap",
            ))
    lines.append("─" * 84)
    return GapInjection(
        block="\n".join(lines),
        citations=citations,
        gap_ids=[g.gap_id for g in gaps],
        confidence=confidence,
    )


def caller_halo(
    graph: GraphStore,
    chroma: ChromaStore,
    repo_id: str,
    gap_chunk_ids: list[str],
    exclude_ids: set[str],
    *,
    max_nodes: int = HALO_MAX_NODES,
) -> tuple[list[str], list[Citation]]:
    """Pull the callers of each gapped chunk into context (docs/09 §9.6).

    A gap on a hub is more actionable when the answer shows what depends on it. Returns
    rendered CODE blocks + `via=graph` citations for up to `max_nodes` caller chunks not
    already present (`exclude_ids`).
    """
    seen = set(exclude_ids)
    blocks: list[str] = []
    citations: list[Citation] = []
    for pid in gap_chunk_ids:
        for nb in graph.neighbors(repo_id, pid, "in"):  # callers
            if nb.chunk_id in seen:
                continue
            seen.add(nb.chunk_id)
            chunk = chroma.get_chunk(repo_id, nb.chunk_id)
            if chunk is None:
                continue
            chunk["via"] = "graph"
            chunk["score"] = round(nb.confidence, 4)
            block, cite = render_block(chunk)
            blocks.append(block)
            citations.append(cite)
            if len(blocks) >= max_nodes:
                return blocks, citations
    return blocks, citations
