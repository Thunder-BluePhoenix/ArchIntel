# 30. MCP Server — ArchIntel as a Model Context Protocol Server

ArchIntel exposes its full intelligence stack as a **first-class MCP server** so any MCP-aware
client (Claude Desktop, Cursor, VS Code, CI pipelines, custom agents) can call its tools,
read its resources, and invoke its prompt templates without touching the web UI.

---

## 30.1 Why an MCP server

The web UI is one surface. The real leverage is placing ArchIntel's gap detection, call-graph
traversal, and commit-history search inside whatever tool the developer already has open —
at the exact moment of confusion, not in a separate tab.

An MCP server gives:
- **Zero-friction distribution** — one line in `claude_desktop_config.json` or a Cursor settings block.
- **IDE-native gap findings** — clients poll `archintel://repo/{id}/gaps` as a live resource;
  Cursor/VS Code can render these as inline diagnostics without any ArchIntel-specific plugin.
- **CI integration** — a GitHub Action calls `review_pr` via the MCP protocol and posts gap deltas
  as PR comments; no HTTP client code needed in the action.
- **MCP registry discoverability** — publishing to Smithery / mcp.so puts ArchIntel in front of
  developers searching for codebase-intelligence tools.

---

## 30.2 Architecture — three deployment modes

```
┌──────────────────────────────────────────────────────────┐
│  MCP Client (Claude Desktop / Cursor / CI / custom)      │
└────────────────────────┬─────────────────────────────────┘
                         │  MCP protocol (stdio or HTTP/SSE)
           ┌─────────────▼──────────────┐
           │   archintel-mcp  process   │  ◄── new entrypoint
           │   backend/archintel/mcp/   │
           └─────────────┬──────────────┘
                         │  in-process or HTTP
           ┌─────────────▼──────────────┐
           │   ArchIntel Engine (core)  │
           │   SQLite · ChromaDB        │
           └────────────────────────────┘
```

### Mode A — Sidecar (default for local installs)
MCP server process runs alongside the FastAPI backend. Both share the same SQLite DB and
ChromaDB directory via path config. No HTTP hop between MCP server and engine — imports
`core` directly (same layering rule: no FastAPI in `core`).

### Mode B — Remote proxy
MCP server is a thin HTTP client to a deployed ArchIntel instance. Useful for SaaS / team
shared deployments. Set `ARCHINTEL_API_URL` and the server forwards every tool call.

### Mode C — Embedded (single binary)
MCP tools run in-process inside the FastAPI server (same process, dual listener). Simplest
to deploy; trades isolation for zero ops overhead. Enabled via `MCP_EMBEDDED=true`.

---

## 30.3 Tools

All tools follow the MCP tool schema: `name`, `description`, `inputSchema` (JSON Schema),
return a list of `content` blocks (text or JSON).

### 30.3.1 Repo lifecycle

| Tool | Inputs | Returns |
|---|---|---|
| `archintel_index_repo` | `repo_url`, `ref?` | `{ job_id, repo_id, status }` |
| `archintel_repo_status` | `repo_id` | `{ state, progress_pct, message, chunk_count }` |
| `archintel_list_repos` | — | `[{ repo_id, owner, name, state, health_score }]` |

### 30.3.2 Intelligence

| Tool | Inputs | Returns |
|---|---|---|
| `archintel_chat` | `repo_id`, `question`, `stream?` | `{ answer, citations, commit_snippets, cost_usd }` |
| `archintel_list_gaps` | `repo_id`, `family?`, `severity?`, `limit?` | `[Gap]` |
| `archintel_gap_detail` | `repo_id`, `gap_id` | `{ gap, chunk_code, evidence }` |
| `archintel_repo_graph` | `repo_id`, `level?`, `focus?`, `depth?` | `GraphSlice` |
| `archintel_repo_history` | `repo_id`, `keyword?`, `file?`, `limit?` | `[CommitOut]` |
| `archintel_health_score` | `repo_id` | `{ overall, test, doc, staleness, dead_code, trend }` |
| `archintel_cross_repo_chat` | `group_id`, `question` | `{ answer, citations }` |
| `archintel_recall` | `repo_id`, `query` | `[EpisodeSnippet]` — past chat episodes |

### 30.3.3 PR review

| Tool | Inputs | Returns |
|---|---|---|
| `archintel_review_pr` | `pr_url`, `repo_id` | `{ diff_stats, blast_radius, gap_delta, summary }` |

`archintel_review_pr` is the CI-native entry point. A GitHub Action calls it with the PR URL;
the tool fetches the diff, overlays the gap detectors, and returns a structured delta report
ready to format as a PR comment.

---

## 30.4 Resources

MCP resources are URI-addressable read-only data. Clients can subscribe to updates.

| URI | MIME | Content |
|---|---|---|
| `archintel://repos` | `application/json` | Repo registry list |
| `archintel://repo/{id}/gaps` | `application/json` | Current gap list (live) |
| `archintel://repo/{id}/health` | `application/json` | Full health report |
| `archintel://repo/{id}/graph` | `application/json` | Graph slice (module level) |
| `archintel://repo/{id}/history` | `application/json` | Commit log |
| `archintel://repo/{id}/chunk/{cid}` | `text/plain` | Raw chunk code + metadata |

Resources are computed on-demand from the same stores the web UI uses.
No separate data path — the resource handler calls the same `engine.*` methods.

---

## 30.5 Prompts

MCP prompts are reusable, parameterised workflow templates.

### `onboard_dev`
**Arguments:** `repo_id`, `focus_area?`

Produces a structured onboarding workflow:
1. `archintel_repo_status` — confirm indexed
2. `archintel_repo_graph` — architecture overview
3. `archintel_list_gaps(severity=high)` — top problems
4. `archintel_repo_history` — recent activity
5. `archintel_chat("who owns the {focus_area} module?")` — ownership

### `review_codebase`
**Arguments:** `repo_id`, `family?`

Systematic gap sweep: list → sort by severity → group by module → narrative report.

### `debug_with_history`
**Arguments:** `repo_id`, `symptom`

Bug-to-commit bisect: `archintel_chat(symptom)` → cited chunks → `archintel_repo_history`
filtered to those files → gap context on the implicated chunks.

### `find_owners`
**Arguments:** `repo_id`, `path`

`archintel_repo_history(file=path)` → most frequent recent authors → bus-factor check.

---

## 30.6 Implementation plan

```
backend/archintel/mcp/
├── server.py          # FastMCP app, tool + resource + prompt registration
├── tools/
│   ├── repos.py       # index_repo, repo_status, list_repos
│   ├── intelligence.py # chat, list_gaps, gap_detail, repo_graph, repo_history
│   ├── health.py      # health_score, cross_repo_chat, recall
│   └── review.py      # review_pr
├── resources.py       # all archintel:// URI handlers
└── prompts.py         # onboard_dev, review_codebase, debug_with_history, find_owners
```

Entry point registered in `pyproject.toml`:
```toml
[project.scripts]
archintel-mcp = "archintel.mcp.server:main"
```

### server.py skeleton

```python
from mcp.server.mcpserver import MCPServer  # mcp>=2 (FastMCP in 1.x)
from archintel.core.engine import ArchIntelEngine

mcp = MCPServer("archintel")

def get_engine() -> ArchIntelEngine:
    # singleton, same pattern as FastAPI engine dependency
    ...

# tools imported and registered in each tools/*.py via @mcp.tool()
# resources registered via @mcp.resource("archintel://...")
# prompts registered via @mcp.prompt()
```

### Layering
`mcp/` is a surface layer (like `api/`). It imports from `core/` only.
Import-linter contract: `mcp` must not import `api`, `jobs`, or `fastapi`.

---

## 30.7 Distribution

### Claude Desktop (`sidecar` mode)
```json
{
  "mcpServers": {
    "archintel": {
      "command": "uvx",
      "args": ["archintel-mcp"],
      "env": {
        "SQLITE_PATH": "~/.archintel/archintel.db",
        "CHROMA_PATH": "~/.archintel/chroma"
      }
    }
  }
}
```

ArchIntel's **Settings page** auto-generates this JSON snippet (with the user's actual paths
filled in) so users copy-paste a single block.

### Docker (team shared)
```bash
docker run -p 8011:8011 \
  -e ARCHINTEL_API_URL=http://archintel-backend:8010 \
  -e MCP_MODE=remote \
  archintel/mcp
```

### Cursor / VS Code
Same config format as Claude Desktop (both support the MCP client spec).

### MCP Registry
Publish to Smithery and mcp.so. The package name `archintel-mcp` (PyPI) enables
`uvx archintel-mcp` with zero pre-install.

---

## 30.8 Done-when (exit criteria)

- `uvx archintel-mcp` starts without error; Claude Desktop connects and lists all 12 tools.
- `archintel_chat` returns a grounded answer with citations to a question about an indexed repo.
- `archintel_list_gaps` returns the same gaps as `/repo-gaps` for the same repo.
- `archintel_review_pr` returns a gap delta report for a real GitHub PR URL.
- All 6 resources resolve via `archintel://` URIs and return valid JSON.
- All 4 prompt templates are listed and render without error.
- `mcp/` passes the import-linter `no FastAPI in mcp surface` contract.
- Settings page renders the correct `claude_desktop_config.json` snippet with real paths.

---

## 30.9 Risks

| Risk | Mitigation |
|---|---|
| FastMCP API churn (pre-1.0) | Pin version; wrap in thin adapter so a version bump is one file |
| `review_pr` latency (clone + gap detect) | Return a job_id immediately; poll for result |
| Resource subscription overhead | Implement lazy pull (no push/subscribe) for v1 |
| Chroma not accessible in sidecar | Document path config clearly; health-check on startup |
