"""ArchIntel MCP server — exposes the full intelligence stack via the MCP protocol.

Run via:
    archintel-mcp          (after `pip install archintel`)
    uvx archintel-mcp      (zero-install)
    mcp dev archintel/mcp/server.py   (dev inspector)

Deployment modes (doc 30 §30.2):
    Sidecar  — runs alongside the FastAPI backend, sharing SQLite + ChromaDB directly.
    Embedded — set MCP_EMBEDDED=true to serve tools inside the FastAPI process.
    Remote   — set ARCHINTEL_API_URL to proxy all tool calls over HTTP.

Tools (12):   index_repo, repo_status, list_repos, chat, list_gaps, gap_detail,
              repo_graph, repo_history, health_score, cross_repo_chat, recall, review_pr
Resources (6): archintel://repos, repo/{id}/gaps, /health, /graph, /history, /chunk/{cid}
Prompts (4):  onboard_dev, review_codebase, debug_with_history, find_owners
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from archintel.mcp import prompts, resources
from archintel.mcp.tools import health, intelligence, repos, review

mcp = MCPServer(
    "archintel",
    instructions=(
        "ArchIntel gives you deep intelligence about any indexed GitHub repository. "
        "Use archintel_list_repos to see what's indexed, archintel_index_repo to add a new one, "
        "then archintel_chat to ask questions, archintel_list_gaps to find problems, "
        "and archintel_repo_graph to explore the architecture."
    ),
)

# Register all tools, resources, and prompts
repos.register(mcp)
intelligence.register(mcp)
health.register(mcp)
review.register(mcp)
resources.register(mcp)
prompts.register(mcp)


def main() -> None:
    """Entry point for the `archintel-mcp` CLI script."""
    mcp.run()


if __name__ == "__main__":
    main()
