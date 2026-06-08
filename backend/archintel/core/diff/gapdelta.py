"""Gap delta (docs/16 §16.5): which gaps a change introduces or resolves.

Scoped to the changed files (the unit a PR review cares about). Runs the detectors over the
re-chunked head content of changed files and diffs the result against the stored base gaps
by (gap type, symbol path). has_test is carried from the base node for CHANGED chunks so an
edit doesn't look like it dropped its test; ADDED chunks start untested (the headline case).
"""

from __future__ import annotations

from archintel.core.diff.overlay import Overlay
from archintel.core.gaps.runner import run_detectors
from archintel.core.graph.store import GraphStore
from archintel.core.models.diff import ChangeStatus, GapDelta
from archintel.core.models.gap import Gap


def compute_gap_delta(
    repo_id: str, overlay: Overlay, base_gaps: list[Gap], graph: GraphStore
) -> GapDelta:
    after_chunks = []
    sym_by_after_id: dict[str, str] = {}
    changed_symbols: set[str] = {c.symbol_path for c in overlay.changes}

    for ch in overlay.changes:
        if ch.after is None:
            continue
        if ch.status is ChangeStatus.CHANGED and ch.base_chunk_id:
            node = graph.get_node(repo_id, ch.base_chunk_id)
            ch.after.has_test = bool(node and node.get("has_test"))
        after_chunks.append(ch.after)
        sym_by_after_id[ch.after.chunk_id] = ch.after.symbol_path

    after_gaps = run_detectors(repo_id, after_chunks) if after_chunks else []
    after_keys = {
        (g.type, sym_by_after_id.get(g.primary_chunk_id, g.primary_chunk_id)) for g in after_gaps
    }

    # base gaps keyed by (type, symbol) — only those on changed-file symbols are comparable
    base_keys: set[tuple] = set()
    base_by_key: dict[tuple, Gap] = {}
    for g in base_gaps:
        node = graph.get_node(repo_id, g.primary_chunk_id) or {}
        sym = node.get("symbol_path", g.primary_chunk_id)
        if sym in changed_symbols:
            key = (g.type, sym)
            base_keys.add(key)
            base_by_key[key] = g

    introduced = [
        g for g in after_gaps
        if (g.type, sym_by_after_id.get(g.primary_chunk_id, g.primary_chunk_id)) not in base_keys
    ]
    resolved = [base_by_key[k] for k in base_keys if k not in after_keys]
    return GapDelta(introduced=introduced, resolved=resolved)
