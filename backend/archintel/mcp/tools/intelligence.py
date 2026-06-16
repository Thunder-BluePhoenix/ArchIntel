"""MCP tools: intelligence — chat, list_gaps, gap_detail, repo_graph, repo_history."""

from __future__ import annotations

from archintel.core.models.chat import ChatRequest
from archintel.mcp._engine import get_engine


def register(mcp):  # noqa: ANN001
    @mcp.tool()
    def archintel_chat(repo_id: str, question: str, provider: str = "") -> dict:
        """Ask a question about an indexed repository.

        Returns a grounded answer with source citations and related commit snippets.
        Optionally specify a provider (groq, anthropic, openai, ollama) to override
        the server default.
        """
        engine = get_engine()
        req = ChatRequest(
            repo_id=repo_id,
            message=question,
            provider=provider or None,
            stream=False,
        )
        resp = engine.chat(req)
        return {
            "answer": resp.answer,
            "citations": [
                {
                    "chunk_id": c.chunk_id,
                    "file": c.file,
                    "symbol_path": c.symbol_path,
                    "start_line": c.start_line,
                    "end_line": c.end_line,
                    "score": round(c.score, 4),
                    "via": c.via,
                }
                for c in resp.citations
            ],
            "commit_snippets": resp.commit_snippets,
            "provider_used": resp.provider_used,
            "model_used": resp.model_used,
            "estimated_cost_usd": resp.estimated_cost_usd,
        }

    @mcp.tool()
    def archintel_list_gaps(
        repo_id: str,
        family: str = "",
        severity: str = "",
        limit: int = 50,
    ) -> dict:
        """List gap findings for a repository, ranked by severity score.

        Families: coverage, consistency, staleness, optimization, infrastructure
        Severities: critical, high, medium, low
        """
        engine = get_engine()
        page = engine.gaps(
            repo_id,
            family=family or None,
            min_severity=severity or None,
            limit=limit,
        )
        return {
            "total": page.total,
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
                    "first_seen_at": g.first_seen_at,
                }
                for g in page.gaps
            ],
            "counts_by_severity": page.counts_by_severity,
        }

    @mcp.tool()
    def archintel_gap_detail(repo_id: str, gap_id: str) -> dict:
        """Fetch the full evidence and affected source code for a single gap."""
        engine = get_engine()
        page = engine.gaps_store.query(repo_id, limit=1000)
        gap = next((g for g in page.gaps if g.gap_id == gap_id), None)
        if gap is None:
            return {"error": f"gap {gap_id!r} not found in repo {repo_id!r}"}
        chunk_code = ""
        try:
            chunk_view = engine.get_chunk(repo_id, gap.primary_chunk_id)
            chunk_code = chunk_view.code
        except Exception:  # noqa: BLE001
            pass
        return {
            "gap_id": gap.gap_id,
            "type": gap.type,
            "family": gap.family,
            "severity": gap.severity,
            "score": round(gap.score, 4),
            "title": gap.title,
            "detail": gap.detail,
            "suggestion": gap.suggestion,
            "evidence": [
                {
                    "chunk_id": e.chunk_id,
                    "file": e.file,
                    "start_line": e.start_line,
                    "end_line": e.end_line,
                    "snippet": e.snippet,
                }
                for e in gap.evidence
            ],
            "chunk_code": chunk_code,
            "first_seen_at": gap.first_seen_at,
            "impact": round(gap.impact, 4),
            "confidence": round(gap.confidence, 4),
        }

    @mcp.tool()
    def archintel_repo_graph(
        repo_id: str,
        level: str = "module",
        focus: str = "",
        depth: int = 2,
        direction: str = "both",
        max_nodes: int = 200,
    ) -> dict:
        """Return a call-graph slice for a repository.

        level: 'module' for a dependency overview, 'symbol' for a focused subgraph.
        focus: symbol_path to centre on (e.g. 'mypackage.auth.verify_token').
        direction: 'in' (callers), 'out' (callees), 'both'.
        """
        engine = get_engine()
        sl = engine.graph_slice(
            repo_id,
            level=level,
            focus=focus or None,
            depth=depth,
            direction=direction,
            max_nodes=max_nodes,
        )
        return {
            "repo_id": sl.repo_id,
            "level": sl.level,
            "node_count": sl.stats.get("node_count", len(sl.nodes)),
            "edge_count": sl.stats.get("edge_count", len(sl.edges)),
            "truncated": sl.truncated,
            "nodes": [
                {
                    "id": n.id,
                    "name": n.name,
                    "type": n.type,
                    "file": n.file,
                    "centrality": round(n.centrality, 4),
                }
                for n in sl.nodes
            ],
            "edges": [
                {"source": e.source, "target": e.target, "confidence": e.confidence}
                for e in sl.edges
            ],
        }

    @mcp.tool()
    def archintel_repo_history(
        repo_id: str,
        keyword: str = "",
        limit: int = 20,
    ) -> dict:
        """Search the commit history for a repository.

        Provide a keyword to search commit messages, or leave empty for recent commits.
        """
        engine = get_engine()
        store = engine._history_store
        if keyword:
            records = store.search(repo_id, keyword, limit=limit)
        else:
            records = store.recent(repo_id, limit=limit)
        return {
            "total": len(records),
            "commits": [
                {
                    "sha": r.sha,
                    "message": r.message,
                    "author": r.author,
                    "ts": r.ts,
                    "files": r.files,
                }
                for r in records
            ],
        }
