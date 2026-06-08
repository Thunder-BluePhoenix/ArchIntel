"""Build a GraphSlice for visualization (docs/02 §2.4, docs/05 §5.6).

Two levels: `module` (collapse symbol nodes to their file, weighted inter-file edges — the
default architecture view) and `symbol` (function-level, optionally a focused N-hop subgraph
around a symbol). Both are capped by `max_nodes` (keeping the highest-centrality nodes) and
report `truncated` + `stats`.
"""

from __future__ import annotations

import json
from collections import defaultdict

from archintel.core.graph.store import GraphStore
from archintel.core.graph.traversal import expand_seeds
from archintel.core.models.graph import GraphEdge, GraphNode, GraphSlice

_EXTERNAL_CAP = 40  # max synthetic external nodes added to a symbol slice


class GraphFocusNotFound(Exception):
    """Raised when a `focus` symbol can't be resolved to a node."""


def _node_from_row(row: dict) -> GraphNode:
    return GraphNode(
        id=row["chunk_id"], name=row["name"], symbol_path=row["symbol_path"],
        file=row["file"], type=row["type"], language=row["language"],
        is_exported=bool(row["is_exported"]), is_entrypoint=bool(row["is_entrypoint"]),
        has_test=bool(row["has_test"]), in_degree=row["in_degree"],
        out_degree=row["out_degree"], centrality=row["centrality"], module=row["file"],
    )


def build_slice(
    graph: GraphStore,
    repo_id: str,
    *,
    level: str = "module",
    focus: str | None = None,
    depth: int = 2,
    direction: str = "both",
    max_nodes: int = 500,
    include_external: bool = False,
) -> GraphSlice:
    """Build a module- or symbol-level (optionally focused) graph slice."""
    rows = graph.all_nodes(repo_id)
    edges = graph.all_edges(repo_id)

    if level == "module":
        return _module_slice(repo_id, rows, edges, max_nodes)
    return _symbol_slice(
        graph, repo_id, rows, edges, focus, depth, direction, max_nodes, include_external
    )


def _external_overlay(
    kept_rows: list[dict],
) -> tuple[list[GraphNode], list[GraphEdge]]:
    """Synthesize external (stdlib/3rd-party) target nodes + edges from `external_calls`."""
    ext_nodes: dict[str, GraphNode] = {}
    ext_edges: list[GraphEdge] = []
    for r in kept_rows:
        for call in json.loads(r.get("external_calls") or "[]"):
            ext_id = f"ext:{call}"
            if ext_id not in ext_nodes:
                if len(ext_nodes) >= _EXTERNAL_CAP:
                    break
                ext_nodes[ext_id] = GraphNode(
                    id=ext_id, name=call, symbol_path=call, file="(external)",
                    type="external", module="(external)",
                )
            ext_edges.append(GraphEdge(
                source=r["chunk_id"], target=ext_id, kind="call", confidence=0.3, external=True
            ))
    return list(ext_nodes.values()), ext_edges


def _module_slice(
    repo_id: str, rows: list[dict], edges: list[dict], max_nodes: int
) -> GraphSlice:
    """Collapse symbol nodes to their file; aggregate cross-file edges by weight."""
    by_id = {r["chunk_id"]: r for r in rows}
    mods: dict[str, dict] = defaultdict(
        lambda: {"symbols": 0, "tested": 0, "exported": 0}
    )
    for r in rows:
        m = mods[r["file"]]
        m["symbols"] += 1
        m["tested"] += int(bool(r["has_test"]))
        m["exported"] += int(bool(r["is_exported"]))

    edge_w: dict[tuple[str, str], dict] = defaultdict(lambda: {"weight": 0, "conf": 0.0})
    for e in edges:
        src = by_id.get(e["source_id"])
        tgt = by_id.get(e["target_id"])
        if not src or not tgt or src["file"] == tgt["file"]:
            continue  # drop intra-module edges at module level
        key = (src["file"], tgt["file"])
        edge_w[key]["weight"] += e["weight"]
        edge_w[key]["conf"] = max(edge_w[key]["conf"], e["confidence"])

    indeg: dict[str, int] = defaultdict(int)
    outdeg: dict[str, int] = defaultdict(int)
    for (s, t), w in edge_w.items():
        outdeg[s] += w["weight"]
        indeg[t] += w["weight"]

    max_deg = max((indeg[m] + outdeg[m] for m in mods), default=0) or 1
    nodes = [
        GraphNode(
            id=mod, name=mod, symbol_path=mod, file=mod, type="module",
            has_test=info["tested"] == info["symbols"] and info["symbols"] > 0,
            in_degree=indeg[mod], out_degree=outdeg[mod],
            centrality=round((indeg[mod] + outdeg[mod]) / max_deg, 4), module=mod,
        )
        for mod, info in mods.items()
    ]
    nodes.sort(key=lambda n: -n.centrality)
    truncated = len(nodes) > max_nodes
    kept = {n.id for n in nodes[:max_nodes]}
    nodes = nodes[:max_nodes]
    out_edges = [
        GraphEdge(source=s, target=t, kind="call", confidence=round(w["conf"], 3),
                  weight=w["weight"])
        for (s, t), w in edge_w.items() if s in kept and t in kept
    ]
    return GraphSlice(
        repo_id=repo_id, level="module", nodes=nodes, edges=out_edges, truncated=truncated,
        stats={"node_count": len(nodes), "edge_count": len(out_edges),
               "module_count": len(mods)},
    )


def _symbol_slice(
    graph: GraphStore, repo_id: str, rows: list[dict], edges: list[dict],
    focus: str | None, depth: int, direction: str, max_nodes: int,
    include_external: bool = False,
) -> GraphSlice:
    """Function-level graph; if `focus` is set, an N-hop subgraph around it."""
    by_id = {r["chunk_id"]: r for r in rows}

    if focus:
        focus_id = graph.find_by_symbol(repo_id, focus)
        if focus_id is None or focus_id not in by_id:
            raise GraphFocusNotFound(focus)
        expansions = expand_seeds(
            graph, repo_id, [focus_id], direction=direction, hops=depth, max_nodes=max_nodes
        )
        keep = {focus_id, *(e.chunk_id for e in expansions)}
        truncated = len(expansions) >= max_nodes
    else:
        # whole symbol graph, capped by centrality
        ordered = sorted(rows, key=lambda r: -r["centrality"])
        keep = {r["chunk_id"] for r in ordered[:max_nodes]}
        truncated = len(rows) > max_nodes

    kept_rows = [by_id[cid] for cid in keep if cid in by_id]
    nodes = [_node_from_row(r) for r in kept_rows]
    out_edges = [
        GraphEdge(source=e["source_id"], target=e["target_id"], kind=e["kind"],
                  confidence=e["confidence"], external=bool(e["external"]), weight=e["weight"])
        for e in edges if e["source_id"] in keep and e["target_id"] in keep
    ]
    stats = {"node_count": len(nodes), "edge_count": len(out_edges)}
    if include_external:
        ext_nodes, ext_edges = _external_overlay(kept_rows)
        nodes.extend(ext_nodes)
        out_edges.extend(ext_edges)
        stats["external_node_count"] = len(ext_nodes)
        stats["node_count"] = len(nodes)
        stats["edge_count"] = len(out_edges)

    return GraphSlice(
        repo_id=repo_id, level="symbol", focus=focus, depth=depth if focus else None,
        nodes=nodes, edges=out_edges, truncated=truncated, stats=stats,
    )
