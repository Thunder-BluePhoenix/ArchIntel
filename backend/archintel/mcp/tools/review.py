"""MCP tools: review — review_pr."""

from __future__ import annotations

from archintel.core.models.diff import DiffChatRequest
from archintel.mcp._engine import get_engine


def register(mcp):  # noqa: ANN001
    @mcp.tool()
    def archintel_review_pr(repo_id: str, pr_url: str, question: str = "") -> dict:
        """Analyse a pull request for gap delta and blast radius.

        Fetches the PR diff, overlays it on the indexed codebase, and returns:
        - diff_stats: files changed, lines added/removed
        - blast_radius: symbol paths of callers affected by the changed functions
        - gap_delta: gaps introduced vs gaps resolved by the change
        - answer: a narrative review

        Requires GITHUB_TOKEN configured in environment or Settings.
        """
        engine = get_engine()
        req = DiffChatRequest(
            repo_id=repo_id,
            pr_url=pr_url,
            message=(
                question
                or "Summarise the changes in this PR and highlight any introduced gaps."
            ),
            stream=False,
        )
        resp = engine.diff_chat(req)
        return {
            "repo_id": resp.repo_id,
            "answer": resp.answer,
            "diff_stats": {
                "files_changed": resp.diff_stats.files_changed if resp.diff_stats else 0,
                "additions": resp.diff_stats.additions if resp.diff_stats else 0,
                "deletions": resp.diff_stats.deletions if resp.diff_stats else 0,
            },
            "blast_radius": {
                "direct_callers": list(resp.blast_radius.direct_callers)
                if resp.blast_radius else [],
                "indirect_callers": list(resp.blast_radius.indirect_callers)
                if resp.blast_radius else [],
                "untested_callers": list(resp.blast_radius.untested_callers)
                if resp.blast_radius else [],
                "summary": resp.blast_radius.summary if resp.blast_radius else "",
            },
            "gap_delta": {
                "introduced": [
                    {
                        "gap_id": g.gap_id,
                        "type": g.type,
                        "severity": g.severity,
                        "title": g.title,
                        "detail": g.detail,
                        "primary_chunk_id": g.primary_chunk_id,
                    }
                    for g in (resp.gap_delta.introduced if resp.gap_delta else [])
                ],
                "resolved": [
                    {
                        "gap_id": g.gap_id,
                        "type": g.type,
                        "title": g.title,
                    }
                    for g in (resp.gap_delta.resolved if resp.gap_delta else [])
                ],
            },
            "provider_used": resp.provider_used,
            "estimated_cost_usd": resp.estimated_cost_usd,
        }
