# 7. Phase Plan

Incremental delivery. Each phase ends with something runnable and testable. Earlier phases prioritize the **core engine** (`backend/archintel/core`) because every surface and the SynapseOS module depend on it. Each phase lists: **Goal · Build · Done-when (exit criteria) · Risks.**

---

## Phase 0 — Backend skeleton + ChromaDB + Claude provider + basic chunking {#phase-0}

**Goal:** end-to-end thinnest slice — index a repo with naive chunking, store in Chroma, answer one question via Claude.

**Build**
- FastAPI app factory, config (`Settings`), error envelope, `/healthz`.
- `ChromaProvider` (collection per repo), `RepoRegistry` (SQLite), `RepoState` machine.
- `LLMProvider`/`EmbeddingProvider` protocols + `ClaudeProvider` + one embedding provider.
- **Naive chunker** (file- or block-level; not yet AST) so the loop is exercisable.
- `/index-repo` (sync or simple background), `/repo-status`, minimal `/chat` (vector search → Claude, no graph/gaps).
- Cloner + discovery (gitignore + default excludes).

**Done-when:** index a small public repo; `/chat` returns a grounded answer with citations; status reaches `READY`.

**Risks:** Chroma persistence config; clone of large repos (cap size early).

---

## Phase 1 — Full AST parser (py + js/ts) + embedding pipeline {#phase-1}

**Goal:** replace naive chunking with real AST chunking; production-grade embedding pipeline.

**Build**
- `python_chunker.py` (stdlib `ast`): functions/classes/methods/module chunks + docstring/decorators/signature/imports/is_exported/is_entrypoint/raw_call_sites/TEST detection.
- `treesitter_chunker.py` (JS/TS/JSX/TSX): same contract via tree-sitter queries.
- `doc_chunker.py` for README/markdown.
- `commits.py` for `last_modified_commit`/`ts`.
- `build_embedding_text` + batched embedding + `content_hash` idempotent upsert + re-index diffing.
- Chunker registry; oversize fallback.

**Done-when:** canonical `Chunk`s for a mixed py+ts repo with correct boundaries, docstrings, metadata; re-index re-embeds only changed chunks. Unit tests on fixture repos.

**Risks:** tree-sitter grammar/build packaging across platforms; arrow-function naming; oversize handling.

---

## Phase 2 — Chat endpoint + web UI {#phase-2}

**Goal:** the real product loop for a human — polished chat over a properly-chunked repo.

**Build**
- Retrieval engine: vector search + metadata filter + context assembly + citations (`via="vector"`).
- Streaming `/chat` (SSE); prompt templates; `reasoning/chat.py`.
- Next.js app: landing (paste URL → index), index-progress, repo workspace, **chat view** with streaming + citation cards + code viewing.
- Typed client from generated OpenAPI (`shared/ts`).

**Done-when:** a user pastes a GitHub URL on the web app, watches indexing, and has a streaming, citation-grounded conversation about the repo.

**Risks:** SSE plumbing through Next; context-window budgeting; citation→source mapping UX.

---

## Phase 3 — Call graph + gap detector {#phase-3}

**Goal:** the two differentiators — relational retrieval and negative retrieval.

**Build**
- Graph: `symbols.py`, `callsites.py`, `resolver.py`, `builder.py`, SQLite `store.py`, `traversal.py`. Fill `calls_out`/`called_by`/`has_test`/degrees/centrality.
- Retrieval `expander.py` (budgeted N-hop) + `ranker.py`; citations gain `via="graph"`.
- Gap detectors (coverage, consistency, staleness) + `scorer.py` + `runner.py` + gap store.
- Endpoints: `/repo-gaps` (filters/sort/paging); gap injection into `/chat` (`via="gap"`, intent classifier).
- Web: **Gap dashboard** (table, filters, severity badges, evidence).

**Done-when:** chat answers improve via caller/callee expansion; `/repo-gaps` returns ranked, filterable gaps; gap-shaped questions surface real gaps. Eval harness (`eval_gaps.py`) reports per-detector precision on fixtures.

**Risks:** resolver precision for dynamic languages (mitigate via confidence + external edges); gap false-positive rate (tune weights, eval-driven).

---

## Phase 4 — Architecture visualization {#phase-4}

**Goal:** see the system, not just chat about it.

**Build**
- `/repo-graph` (module + symbol levels, focus/depth/direction, external toggle, node cap).
- Web **graph view**: interactive canvas (Cytoscape or React Flow), node inspector (chunk details, gaps on node), module↔symbol drill-down, edge-confidence styling, "explain this subgraph" → chat.

**Done-when:** module dependency graph + focused call-graph subgraphs render interactively; clicking a node opens its chunk + its gaps; "explain" produces a grounded narrative.

**Risks:** layout performance on large graphs (cap + virtualize + module collapse by default).

---

## Phase 5 — Chrome extension {#phase-5}

**Goal:** chat about the repo you're looking at on github.com.

**Build**
- MV3 manifest; content script detects current `owner/name` (+ ref) from the GitHub page.
- Side-panel chat UI (reuses web chat components/patterns); popup "index this repo".
- Shared typed client; background service worker handles API + session.
- Auto-trigger `/index-repo` (reuse if `READY`); reflect status in the panel.

**Done-when:** on any GitHub repo page, open the side panel and chat; un-indexed repos auto-index then become chattable.

**Risks:** MV3 service-worker lifecycle; cross-origin to backend (host permissions/CORS); detecting non-default refs.

---

## Phase 6 — CLI tool {#phase-6}

**Goal:** terminal-native workflow; also the cleanest consumer of `core` directly.

**Build**
- Typer app `archintel`: `index`, `chat` (REPL), `gaps` (rich table), `graph` (`--export dot|json`), `status`.
- `client.py` dual-mode: talk to a running backend **or** embed `core` in-process (no server) — validates the layering rule and the SynapseOS embedding path.
- Rich rendering (tables, trees, progress, streamed tokens).

**Done-when:** `archintel index <url>` then `archintel chat <repo>` works both against a server and fully local/in-process; `gaps`/`graph` render usefully.

**Risks:** packaging tree-sitter + Chroma for a pip-installable CLI; in-process Chroma path config.

---

## Phase 7 — Gemini + Ollama providers {#phase-7}

**Goal:** resilience, cost control, and offline capability via the fallback chain.

**Build**
- `GeminiProvider` (fallback) + `OllamaProvider` (local LLM + local embeddings).
- `FallbackLLMProvider`: ordered chain, retry/backoff, advance on retryable failure; `provider_used` reporting.
- Per-request `provider` override; per-deployment pinning (e.g. local-only).
- Local embedding provider (sentence-transformer) wired for offline indexing.

**Done-when:** killing Claude credentials transparently falls back to Gemini then Ollama; a fully-offline run (Ollama + local embeddings) indexes and chats with zero external calls.

**Risks:** capability differences (context window, tools) across providers; embedding-model mismatch (enforced via per-collection `embedding_model`).

---

## Phase 8 — SynapseOS memory module interface {#phase-8}

**Goal:** expose ArchIntel as a codebase **memory module** SynapseOS can consume.

**Build**
- `MemoryModule` adapter over `core.engine`:
  - `index(repo_url, ref) -> repo_id`
  - `recall(repo_id, query) -> StructuredRecall` (chunks + relevant graph slice + relevant gaps + citations)
  - `status(repo_id)`, `forget(repo_id)`
- Conform to SynapseOS's memory-provider contract + provider-routing handoff (let host supply LLM/embeddings/keys).
- Local-first defaults (Ollama + local embeddings) for self-hosted SynapseOS.
- Structured (non-prose) recall payload so host agents get graph-shaped memory, not just text.

**Done-when:** SynapseOS registers ArchIntel as a memory source, indexes a repo, and `recall()` returns structured chunks+graph+gaps usable by host agents; runs fully local when configured.

**Risks:** contract churn on the SynapseOS side (keep the adapter thin; isolate coupling to this module); auth/key delegation.

---

## Phase 11 — MCP Server {#phase-11}

**Goal:** expose ArchIntel's full intelligence stack as a Model Context Protocol server so any
MCP-aware client (Claude Desktop, Cursor, CI pipelines) can call its tools without touching
the web UI.

**Build**
- `backend/archintel/mcp/server.py` — FastMCP app, tool + resource + prompt registration.
- `mcp/tools/` — 12 tools across repos/intelligence/health/review (see [doc 30](30-mcp-server.md)).
- `mcp/resources.py` — 6 `archintel://` URI handlers (gaps, health, graph, history, chunk, repos).
- `mcp/prompts.py` — 4 reusable prompt templates (onboard_dev, review_codebase, debug_with_history, find_owners).
- `pyproject.toml` script entry `archintel-mcp` (`uvx archintel-mcp` zero-install).
- Settings page: auto-generated `claude_desktop_config.json` snippet with real paths.
- Import-linter contract: `mcp/` must not import `api/`, `jobs/`, or `fastapi`.

**Done-when:** `uvx archintel-mcp` starts; Claude Desktop connects and lists all 12 tools;
`archintel_chat`, `archintel_list_gaps`, and `archintel_review_pr` return correct results for
an indexed repo; all 6 resources resolve; Settings page renders the install snippet.

**Risks:** FastMCP API churn (pin version); `review_pr` latency (return job_id, poll); Chroma
path config in sidecar mode.

---

## Phase 12 — MCP Client + Provider Adapter + Agent Loop {#phase-12}

**Goal:** make ArchIntel's own chat an **agentic loop** driven by any LLM provider (Groq,
Claude, OpenAI, Ollama) via a built-in MCP client — no dependency on Claude Desktop.

**Build**
- `core/agent/types.py` — `Message`, `MCPTool`, `ToolCall`, `FinalAnswer`, `AgentResult`, `AgentEvent`.
- `core/agent/loop.py` — `AgentLoop` (sync `run` + async `stream`; `max_rounds` guard).
- `core/agent/mcp_client.py` — `MCPClient` (in-process, stdio, HTTP/SSE transports).
- `core/agent/registry.py` — `MCPRegistry` (aggregates ArchIntel + external MCP servers).
- `core/agent/adapters/` — `ToolCallingAdapter` Protocol + `GroqAdapter`, `AnthropicAdapter`, `OpenAIAdapter`, `OllamaAdapter`.
- `api/routes_agent.py` — `POST /agent-chat` (SSE stream of `AgentEvent`s), `GET /agent/providers`.
- Web: chat mode toggle (RAG | Agent), `ToolCallCard.tsx` collapsible, `AgentProvidersPanel` in Settings.
- CLI: `archintel agent chat` streams tool panels + tokens in Rich.
- External MCP servers wired via `MCP_SERVERS` env (GitHub, Linear, filesystem).
- Cost tracking: each LLM call in the loop appends a `cost_event`.

**Done-when:** `POST /agent-chat` with Groq answers "what are the top coverage gaps?" using
`archintel_list_gaps` + `archintel_gap_detail` automatically; `OllamaAdapter` works fully
offline; GitHub MCP connected → PR-description answer cites both GitHub + gap delta; web
Agent mode shows tool-call cards between tokens; cost tracked per run.

**Risks:** LLM tool-calling quality varies by model (document model recommendations); external
MCP subprocess lifecycle (supervise + timeout); latency (stream tool cards so UI shows
progress); cost blow-up (`max_rounds` + per-run cap).

---

## Cross-cutting (every phase)
- **Tests:** unit (chunker/resolver/detectors) + integration (full ingest of fixture repos) grow with each phase.
- **Type sync:** regenerate `shared/schema/openapi.json` + `shared/ts` whenever the API changes.
- **Layering rule enforced:** `core/` imports no web framework (keeps Phases 6, 8, 11 & 12 thin).
- **Observability:** structured logs + per-stage timing from Phase 0; provider/usage metrics from Phase 7.

## Dependency graph of phases
```
P0 ──> P1 ──> P2 ──> P3 ──> P4
                 └──> P5
                 └──> P6
       P0 ─────────────────> P7 (providers can land after P2; needed before P8 local-first)
P3 + P6 + P7 ──────────────> P8
P3 + P8 + P10 ─────────────> P11 (MCP Server needs gaps + graph + multi-repo)
P11 + P7 ──────────────────> P12 (Agent Loop needs MCP Server tools + provider adapters)
```
