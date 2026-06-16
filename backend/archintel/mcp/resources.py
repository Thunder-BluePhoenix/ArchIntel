"""MCP resources — archintel:// URI handlers (doc 30 §30.4)."""

from __future__ import annotations

import json

from archintel.mcp._engine import get_engine


def register(mcp):  # noqa: ANN001
    @mcp.resource("archintel://repos")
    def resource_repos() -> str:
        """All indexed repositories — names, states, and health scores."""
        engine = get_engine()
        records = engine.list_indexed()
        out = []
        for r in records:
            health_score = None
            if r.state.value == "ready":
                try:
                    report = engine.health_report(r.repo_id)
                    health_score = report.overall
                except Exception:  # noqa: BLE001
                    pass
            out.append({
                "repo_id": r.repo_id,
                "owner": r.owner,
                "name": r.name,
                "state": r.state.value,
                "chunk_count": r.chunk_count,
                "health_score": health_score,
            })
        return json.dumps(out, indent=2)

    @mcp.resource("archintel://repo/{repo_id}/gaps")
    def resource_gaps(repo_id: str) -> str:
        """Current gap findings for a repository (live, re-read on each access)."""
        engine = get_engine()
        page = engine.gaps(repo_id, limit=200)
        return json.dumps(
            {
                "repo_id": repo_id,
                "total": page.total,
                "counts_by_severity": page.counts_by_severity,
                "gaps": [
                    {
                        "gap_id": g.gap_id,
                        "type": g.type,
                        "family": g.family,
                        "severity": g.severity,
                        "score": round(g.score, 4),
                        "primary_chunk_id": g.primary_chunk_id,
                        "title": g.title,
                        "detail": g.detail,
                    }
                    for g in page.gaps
                ],
            },
            indent=2,
        )

    @mcp.resource("archintel://repo/{repo_id}/health")
    def resource_health(repo_id: str) -> str:
        """Full health report for a repository."""
        engine = get_engine()
        report = engine.health_report(repo_id)
        sub = report.sub_scores
        all_draggers = [d for ds in report.draggers.values() for d in ds]
        return json.dumps(
            {
                "repo_id": report.repo_id,
                "overall": report.overall,
                "test_coverage": sub.test_coverage,
                "doc_coverage": sub.doc_coverage,
                "staleness": sub.staleness,
                "dead_code": sub.dead_code,
                "staleness_confidence": report.staleness_confidence,
                "trend": [
                    {"overall": t.overall, "computed_at": t.computed_at}
                    for t in report.trend
                ],
                "draggers": [
                    {"gap_id": d.gap_id, "type": d.type, "severity": d.severity}
                    for d in all_draggers[:10]
                ],
            },
            indent=2,
        )

    @mcp.resource("archintel://repo/{repo_id}/graph")
    def resource_graph(repo_id: str) -> str:
        """Module-level call graph for a repository."""
        engine = get_engine()
        sl = engine.graph_slice(repo_id, level="module", max_nodes=400)
        return json.dumps(
            {
                "repo_id": sl.repo_id,
                "level": sl.level,
                "node_count": sl.stats.get("node_count", len(sl.nodes)),
                "edge_count": sl.stats.get("edge_count", len(sl.edges)),
                "truncated": sl.truncated,
                "nodes": [
                    {"id": n.id, "name": n.name, "type": n.type, "file": n.file}
                    for n in sl.nodes
                ],
                "edges": [
                    {"source": e.source, "target": e.target, "confidence": e.confidence}
                    for e in sl.edges
                ],
            },
            indent=2,
        )

    @mcp.resource("archintel://repo/{repo_id}/history")
    def resource_history(repo_id: str) -> str:
        """Recent commit history for a repository (last 50 commits)."""
        engine = get_engine()
        records = engine._history_store.recent(repo_id, limit=50)
        return json.dumps(
            {
                "repo_id": repo_id,
                "total": len(records),
                "commits": [
                    {
                        "sha": r.sha,
                        "message": r.message,
                        "author": r.author,
                        "ts": r.ts,
                        "files": r.files[:10],
                    }
                    for r in records
                ],
            },
            indent=2,
        )

    @mcp.resource("archintel://repo/{repo_id}/chunk/{chunk_id}")
    def resource_chunk(repo_id: str, chunk_id: str) -> str:
        """Raw source code and metadata for a single chunk."""
        engine = get_engine()
        view = engine.get_chunk(repo_id, chunk_id)
        return json.dumps(
            {
                "chunk_id": view.chunk_id,
                "repo_id": view.repo_id,
                "file": view.file,
                "symbol_path": view.symbol_path,
                "type": view.type,
                "language": view.language,
                "start_line": view.start_line,
                "end_line": view.end_line,
                "code": view.code,
                "last_author": view.last_author,
                "churn_count": view.churn_count,
            },
            indent=2,
        )
