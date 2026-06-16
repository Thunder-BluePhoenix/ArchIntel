"""MCP tools: health — health_score, cross_repo_chat, recall."""

from __future__ import annotations

from archintel.core.models.chat import ChatRequest
from archintel.mcp._engine import get_engine


def register(mcp):  # noqa: ANN001
    @mcp.tool()
    def archintel_health_score(repo_id: str) -> dict:
        """Return the health score and sub-scores for a repository.

        Overall score is 0–100 (higher = healthier). Sub-scores cover:
        test coverage, documentation coverage, staleness, and dead-code.
        Also returns the top 'draggers' — gaps pulling the score down.
        """
        engine = get_engine()
        report = engine.health_report(repo_id)
        sub = report.sub_scores
        # draggers is a dict keyed by sub-score name → list[HealthDragger]
        all_draggers = [d for ds in report.draggers.values() for d in ds]
        return {
            "repo_id": report.repo_id,
            "overall": report.overall,
            "test_coverage": sub.test_coverage,
            "doc_coverage": sub.doc_coverage,
            "staleness": sub.staleness,
            "dead_code": sub.dead_code,
            "commit_sha": report.commit_sha,
            "staleness_confidence": report.staleness_confidence,
            "trend": [
                {"overall": t.overall, "computed_at": t.computed_at}
                for t in report.trend
            ],
            "draggers": [
                {
                    "gap_id": d.gap_id,
                    "type": d.type,
                    "severity": d.severity,
                }
                for d in all_draggers[:10]
            ],
        }

    @mcp.tool()
    def archintel_cross_repo_chat(group_id: str, question: str) -> dict:
        """Ask a question that spans all repositories in a repo group.

        Citations are tagged with their source repo so the answer can be traced
        back to specific codebases.
        """
        engine = get_engine()
        req = ChatRequest(
            repo_id="",
            repo_group_id=group_id,
            message=question,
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
                    "repo_id": c.repo_id,
                    "repo_name": c.repo_name,
                    "score": round(c.score, 4),
                }
                for c in resp.citations
            ],
            "provider_used": resp.provider_used,
            "estimated_cost_usd": resp.estimated_cost_usd,
        }

    @mcp.tool()
    def archintel_recall(repo_id: str, query: str) -> dict:
        """Search past chat episodes for this repository.

        Returns snippets of previous Q&A sessions semantically similar to the query —
        institutional memory accumulated across all sessions.
        """
        engine = get_engine()
        structured = engine.recall(repo_id, query, top_k=10)
        return {
            "repo_id": repo_id,
            "query": query,
            "query_intent": structured.query_intent,
            "episodes": [
                {
                    "question": e.question,
                    "answer_snippet": (e.answer or "")[:300],
                    "created_at": e.created_at,
                }
                for e in structured.episodes
            ],
            "related_chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "file": c.file,
                    "symbol_path": c.symbol_path,
                }
                for c in structured.chunks[:5]
            ],
        }
