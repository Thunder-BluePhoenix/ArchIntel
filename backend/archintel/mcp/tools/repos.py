"""MCP tools: repo lifecycle — index_repo, repo_status, list_repos."""

from __future__ import annotations

from archintel.mcp._engine import get_engine


def register(mcp):  # noqa: ANN001
    @mcp.tool()
    def archintel_index_repo(repo_url: str, ref: str = "") -> dict:
        """Index a GitHub repository (or local path) so it can be queried.

        Returns the repo_id. If the repo is already indexed and up-to-date,
        returns the existing record without re-work (idempotent).
        """
        engine = get_engine()
        record = engine.index(repo_url, ref or None)
        return {
            "repo_id": record.repo_id,
            "owner": record.owner,
            "name": record.name,
            "state": record.state.value,
            "chunk_count": record.chunk_count,
            "ref": record.ref,
            "commit_sha": record.commit_sha,
        }

    @mcp.tool()
    def archintel_repo_status(repo_id: str) -> dict:
        """Return the current indexing state and metadata for a repo.

        States: queued → cloning → parsing → chunking → graphing → embedding
                → detecting_gaps → ready | failed
        """
        engine = get_engine()
        status = engine.status(repo_id)
        return {
            "repo_id": status.repo_id,
            "state": status.state.value,
            "progress": status.progress,
            "step_detail": status.step_detail,
            "chunk_count": status.chunk_count,
            "edge_count": status.edge_count,
            "gap_count": status.gap_count,
            "index_cost_usd": status.index_cost_usd,
            "error": status.error,
        }

    @mcp.tool()
    def archintel_list_repos() -> list[dict]:
        """List all indexed repositories with their state and health score."""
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
                "ref": r.ref,
                "health_score": health_score,
            })
        return out
