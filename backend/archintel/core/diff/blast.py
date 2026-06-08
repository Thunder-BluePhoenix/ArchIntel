"""Blast-radius analysis (docs/16 §16.4): who depends on the changed code.

Walks caller (in-) edges from the affected chunks via the persistent call graph; direct =
1 hop, indirect = deeper; flags callers lacking a test so reviewers see untested fan-out.
"""

from __future__ import annotations

from archintel.core.graph.store import GraphStore
from archintel.core.models.diff import BlastRadius

MAX_HOPS = 3
MAX_NODES = 200


def blast_radius(
    graph: GraphStore, repo_id: str, affected_ids: list[str], *, max_hops: int = MAX_HOPS
) -> BlastRadius:
    direct: dict[str, str] = {}    # chunk_id → symbol_path
    indirect: dict[str, str] = {}
    untested: set[str] = set()
    seen = set(affected_ids)
    frontier = list(affected_ids)

    for hop in range(1, max_hops + 1):
        nxt: list[str] = []
        for cid in frontier:
            for nb in graph.neighbors(repo_id, cid, "in"):  # callers
                if nb.chunk_id in seen:
                    continue
                seen.add(nb.chunk_id)
                node = graph.get_node(repo_id, nb.chunk_id) or {}
                sym = node.get("symbol_path", nb.chunk_id)
                (direct if hop == 1 else indirect)[nb.chunk_id] = sym
                if not node.get("has_test"):
                    untested.add(sym)
                nxt.append(nb.chunk_id)
                if len(seen) >= MAX_NODES:
                    break
            if len(seen) >= MAX_NODES:
                break
        frontier = nxt
        if not frontier:
            break

    d, i = sorted(direct.values()), sorted(indirect.values())
    summary = (
        f"{len(d)} direct caller(s), {len(i)} indirect; "
        f"{len(untested)} affected symbol(s) lack a test."
        if (d or i) else "No callers found — the change is a leaf (or callers are unresolved)."
    )
    return BlastRadius(
        direct_callers=d, indirect_callers=i, untested_callers=sorted(untested), summary=summary
    )
