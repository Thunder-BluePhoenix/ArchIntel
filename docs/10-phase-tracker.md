# 10. Phase Tracker

> **Living document.** Update this file manually (or via `scripts/`) as implementation progresses. Check boxes (`[ ]` → `[x]`), fill dates/metrics, flip status badges, and log decisions/risks below. The authoritative *plan* is [Phase Plan](07-phase-plan.md); this is its *execution state*.

---

## 1. Tracker header

| | |
|---|---|
| **Project** | ArchIntel |
| **Current phase** | Phase 0 — Backend skeleton |
| **Overall progress** | `░░░░░░░░░░` 0% |
| **Last updated** | _(blank — fill on each edit)_ |
| **Updated by** | _(blank)_ |

**Progress math:** 13 phases (0, 1, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 9, 10), each worth ~7.7%. A phase counts toward progress only when its status is ✅ COMPLETE (in-progress phases do not partially count, to keep the bar honest). Update the bar from the status table below: `filled = round(complete_count / 13 * 10)` blocks. _(The `.5` phases — 2.5 cost tracking, 3.5 repo health — are thin layers introduced by docs 17/20; they count as full phases here for tracking purposes.)_

### Quick status summary

| Phase | Name | Status |
|---|---|---|
| 0 | Backend skeleton + ChromaDB + Claude + basic chunking | ⬜ NOT STARTED |
| 1 | Full AST parser (py + js/ts) + embedding pipeline | ⬜ NOT STARTED |
| 2 | Chat endpoint + web UI | ⬜ NOT STARTED |
| 2.5 | Cost tracking — basic ([doc 20](20-cost-tracking.md)) | ⬜ NOT STARTED |
| 3 | Call graph + gap detector | ⬜ NOT STARTED |
| 3.5 | Repo health score ([doc 17](17-repo-health-score.md)) | ⬜ NOT STARTED |
| 4 | Architecture visualization | ⬜ NOT STARTED |
| 5 | Chrome extension | ⬜ NOT STARTED |
| 6 | CLI tool | ⬜ NOT STARTED |
| 7 | Gemini + Ollama providers | ⬜ NOT STARTED |
| 8 | SynapseOS memory module interface | ⬜ NOT STARTED |
| 9 | Diff-aware chat + webhook re-index ([docs 16](16-diff-aware-chat.md)/[18](18-webhook-reindex.md)) | ⬜ NOT STARTED |
| 10 | Multi-repo support + NL graph queries ([docs 13](13-multi-repo.md)/[19](19-nl-graph-queries.md)) | ⬜ NOT STARTED |

**Legend:** ⬜ NOT STARTED · 🔄 IN PROGRESS · ✅ COMPLETE · ❌ BLOCKED

> **Note on `.5` phases & 9/10:** Phases 2.5, 3.5, 9, and 10 were introduced by the extended specs (docs 11–22) and are not in the original [Phase Plan](07-phase-plan.md). Their full per-phase sections are at the end of §2 (after Phase 8) to preserve numeric ordering of the original phases; 2.5 and 3.5 are summarized inline near their neighbors.

---

## 2. Per-phase tracking

---

### Phase 0 — Backend skeleton + ChromaDB + Claude provider + basic chunking

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** End-to-end thinnest slice — index a repo with naive chunking, store in Chroma, answer one question via Claude.

**Tasks**
- [ ] FastAPI app factory created (`main.py`) with lifespan/startup
- [ ] Pydantic `Settings` config wired (`config.py`); `.env.example` populated
- [ ] Error envelope middleware + exception handlers (`api/errors.py`)
- [ ] `/healthz` endpoint returns 200 with provider/embedder reachability
- [ ] ChromaDB embedded mode connected (`store/chroma.py`)
- [ ] Per-repo collection create/get helper (`repo_{repo_id}`)
- [ ] `RepoRegistry` SQLite table created + Alembic migration
- [ ] `RepoState` machine implemented (enum + transitions)
- [ ] `LLMProvider` protocol defined (`providers/base.py`)
- [ ] `EmbeddingProvider` protocol defined (`providers/base.py`)
- [ ] Provider factory (`providers/factory.py`) builds from config
- [ ] `ClaudeProvider` implemented (complete + stream) and unit-tested
- [ ] One `EmbeddingProvider` implemented (hosted or local)
- [ ] Naive chunker (file-/block-level) implemented (`chunking/`)
- [ ] `chunk_id` + `content_hash` computation implemented
- [ ] Cloner (shallow clone + ref→SHA pinning + cache) (`ingestion/cloner.py`)
- [ ] File discovery (gitignore + default excludes + size cap) (`ingestion/discovery.py`)
- [ ] Ingestion pipeline orchestrator skeleton (`ingestion/pipeline.py`)
- [ ] `POST /index-repo` endpoint wired (202 + poll_url; idempotent reuse)
- [ ] `GET /repo-status/{repo_id}` endpoint wired
- [ ] Minimal `POST /chat` (embed query → vector search → Claude → citations)
- [ ] Background job queue skeleton (`jobs/queue.py`, `jobs/index_job.py`)
- [ ] `docker-compose.yml` runs backend + ChromaDB
- [ ] `Makefile` targets: `backend`, `index`, `test`
- [ ] Structured logging (`structlog`) on each pipeline stage
- [ ] End-to-end smoke test: index a small public repo, `/chat` returns a grounded answer

**Exit criteria**
- _(verbatim from plan)_ Index a small public repo; `/chat` returns a grounded answer with citations; status reaches `READY`.
- Added: re-running `/index-repo` on the same repo+ref reuses the existing index (no re-clone) within 1 request.
- Added: smoke test runs in CI against a pinned fixture repo and passes.
- Added: `core/` contains zero `import fastapi` (layering check passes — see §3).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Chunks indexed (smoke repo): ___
- Benchmarks: index time for smoke repo ___ s; `/chat` p50 latency ___ ms

---

### Phase 1 — Full AST parser (py + js/ts) + embedding pipeline

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Replace naive chunking with real AST chunking; production-grade embedding pipeline.

**Tasks**
- [ ] `Chunker` protocol + emission helpers (`chunking/base.py`)
- [ ] Chunker registry: language → chunker (`chunking/registry.py`)
- [ ] `python_chunker.py`: function/class/method/module chunks via stdlib `ast`
- [ ] Python: docstring extraction (`ast.get_docstring`)
- [ ] Python: decorators rendered from `decorator_list`
- [ ] Python: signature extraction (args + return annotation)
- [ ] Python: module-level imports collected + attached to chunks
- [ ] Python: `is_exported` (underscore / `__all__`) detection
- [ ] Python: `is_entrypoint` (`__main__`, route/CLI decorators) detection
- [ ] Python: `raw_call_sites` collection (`ast.Call`)
- [ ] Python: TEST chunk detection (path/name/decorator conventions)
- [ ] tree-sitter integration + grammar loading by extension (`treesitter_chunker.py`)
- [ ] JS/TS: function/class/method/arrow-binding chunks via TS queries
- [ ] JS/TS: interface/type-alias declaration chunks (TS)
- [ ] JS/TS: JSDoc/leading-comment docstring extraction
- [ ] JS/TS: signature, imports, `export`/`is_exported`, decorators
- [ ] JS/TS: `raw_call_sites` (`call_expression`, `new_expression`)
- [ ] JS/TS: TEST detection (`*.test/spec`, `describe/it/test`)
- [ ] Oversize-chunk fallback (statement-boundary split, shared symbol_path)
- [ ] `doc_chunker.py`: README/markdown → DOC chunks
- [ ] `commits.py`: per-chunk `last_modified_commit` + `last_modified_ts` via git
- [ ] `build_embedding_text(chunk)` composer implemented
- [ ] Batched embedding with backoff (respect `max_batch`)
- [ ] `content_hash` diff → idempotent upsert (re-embed only changed)
- [ ] Re-index path: added/changed/removed chunk handling
- [ ] Unit tests: python chunker on fixture repo (boundaries, metadata)
- [ ] Unit tests: tree-sitter chunker on fixture repo
- [ ] Integration test: mixed py+ts repo full ingest

**Exit criteria**
- _(verbatim)_ Canonical `Chunk`s for a mixed py+ts repo with correct boundaries, docstrings, metadata; re-index re-embeds only changed chunks. Unit tests on fixture repos.
- Added: ≥95% of functions/classes in fixture repos produce exactly one chunk with correct `start/end_line`.
- Added: re-indexing an unchanged repo performs 0 embedding calls.
- Added: tree-sitter grammars build/load on CI (linux) and local (darwin).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Chunks indexed (fixture repos): py ___ / ts ___
- Benchmarks: chunk throughput ___ chunks/s; embed throughput ___ chunks/s

---

### Phase 2 — Chat endpoint + web UI

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** The real product loop for a human — polished chat over a properly-chunked repo.

**Tasks**
- [ ] Retriever: vector search + metadata filter (`retrieval/retriever.py`)
- [ ] Context assembler + citation builder (`retrieval/context.py`)
- [ ] Token budgeting for context window (code-first fill)
- [ ] Prompt templates (`reasoning/prompts.py`)
- [ ] Chat orchestrator (`reasoning/chat.py`)
- [ ] Streaming `/chat` over SSE (`ChatStreamEvent`: citations/token/done/error)
- [ ] Non-streaming `/chat` path (`stream:false`)
- [ ] OpenAPI spec generated → `shared/schema/openapi.json`
- [ ] TS types generated → `shared/ts` (`scripts/gen_types.py`)
- [ ] Next.js app scaffold (App Router, Tailwind, shadcn/ui)
- [ ] Landing page: repo URL form → `POST /index-repo`
- [ ] Index-progress UI (polls `/repo-status`, shows `RepoState`)
- [ ] Repo workspace shell (`repo/[repoId]`)
- [ ] Chat view: composer, streaming renderer, message list
- [ ] Citation cards with syntax highlighting (shiki) + line refs
- [ ] Typed API client (`web/src/lib/api.ts`) + SSE helper (`lib/sse.ts`)
- [ ] TanStack Query hooks (`useRepoStatus`, `useChat`)
- [ ] Integration test: index → chat returns citations (backend)
- [ ] Manual E2E: paste URL → watch index → stream a grounded conversation

**Exit criteria**
- _(verbatim)_ A user pastes a GitHub URL on the web app, watches indexing, and has a streaming, citation-grounded conversation about the repo.
- Added: every assistant message renders ≥1 clickable citation resolving to real source lines.
- Added: SSE stream survives a mid-stream provider chunk delay without dropping (reconnect/heartbeat).
- Added: generated TS types match the live OpenAPI (drift check in CI passes).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: time-to-first-token ___ ms; full answer p50 ___ ms

---

### Phase 3 — Call graph + gap detector

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** The two differentiators — relational retrieval and negative retrieval.

**Tasks**
- [ ] Symbol table construction per module + import aliasing (`graph/symbols.py`)
- [ ] Call-site extraction from AST (`graph/callsites.py`)
- [ ] Call resolver: local/import/qualified/heuristic + confidence (`graph/resolver.py`)
- [ ] External (stdlib/3rd-party) edge retention (`external_calls`)
- [ ] Graph builder: insert edges, fill `calls_out`/`called_by` (`graph/builder.py`)
- [ ] `has_test` derivation from test→code edges
- [ ] Degrees + centrality computation
- [ ] SQLite graph store (`nodes`, `edges`, bidirectional indexes) (`graph/store.py`)
- [ ] N-hop traversal / subgraph extraction (`graph/traversal.py`)
- [ ] Call-graph expansion at query time, budgeted (`retrieval/expander.py`)
- [ ] Re-ranker for seed + expanded context (`retrieval/ranker.py`)
- [ ] Citations gain `via="graph"`
- [ ] `GapDetector` protocol + scoring helpers (`gaps/base.py`)
- [ ] Coverage detectors: untested / undocumented / orphan / no-error-handling (`gaps/coverage.py`)
- [ ] Consistency detectors: docstring/doc/test/contract drift (`gaps/consistency.py`)
- [ ] Staleness detectors: stale doc / neighborhood / test (`gaps/staleness.py`)
- [ ] Gap scorer: combine + severity bucketing (`gaps/scorer.py`)
- [ ] Gap runner: run all detectors, persist (`gaps/runner.py`)
- [ ] Gap store SQLite table + queries (`store/gapstore.py`)
- [ ] `GET /repo-gaps` with family/type/severity/path filters + sort + paging
- [ ] Intent classifier (`reasoning/intent.py`) — factual/relational/gap-shaped
- [ ] Gap-lexicon + family prototype embeddings (per doc 09 §9.1)
- [ ] Gap injection into `/chat` (budget, cap, `via="gap"`) per doc 09 §9.2
- [ ] Adjacency gate for surface-factual queries (doc 09 §9.1.4)
- [ ] Gap-adjacent call-graph expansion (doc 09 §9.6)
- [ ] `gaps_computed_at` / `gaps_commit_sha` / freshness fields (doc 09 §9.5)
- [ ] Web: gap dashboard (table, filters, severity badges, evidence)
- [ ] Eval harness (`scripts/eval_gaps.py`) on seeded-gap fixtures
- [ ] Unit tests: resolver precision; each detector; scorer

**Exit criteria**
- _(verbatim)_ Chat answers improve via caller/callee expansion; `/repo-gaps` returns ranked, filterable gaps; gap-shaped questions surface real gaps. Eval harness reports per-detector precision on fixtures.
- Added: resolver achieves ≥80% precision on the fixture-repo call edges (measured vs hand-labeled).
- Added: each gap detector ≥70% precision on seeded fixtures; no detector emits >X% of total as duplicates.
- Added: "how does auth work" on a gap-seeded fixture surfaces auth gaps via the adjacency gate (doc 09 §9.4 example b reproduced).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Edges built (fixture): ___  ·  Gaps detected (fixture): ___
- Benchmarks: resolver precision ___% ; gap precision (per detector) ___% ; graph build time ___ s

---

### Phase 4 — Architecture visualization

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** See the system, not just chat about it.

**Tasks**
- [ ] `GET /repo-graph` endpoint: `level`, `focus`, `depth`, `direction`, `include_external`, `max_nodes`
- [ ] Module-level graph collapse (symbol → module, weighted edges)
- [ ] Symbol-level focused subgraph extraction
- [ ] `GraphSlice` truncation + stats population
- [ ] Web graph view scaffold (`repo/[repoId]/graph`)
- [ ] Graph canvas component (Cytoscape or React Flow)
- [ ] Node inspector: chunk details + gaps-on-node
- [ ] Module ↔ symbol drill-down interaction
- [ ] Edge-confidence visual styling (certain vs heuristic)
- [ ] "Explain this subgraph" → chat handoff with focus context
- [ ] Hooks: `useGraph`
- [ ] Integration test: `/repo-graph` module + focused subgraph shapes
- [ ] Manual E2E: render module graph, drill into a function, open its gaps

**Exit criteria**
- _(verbatim)_ Module dependency graph + focused call-graph subgraphs render interactively; clicking a node opens its chunk + its gaps; "explain" produces a grounded narrative.
- Added: graph view renders a ≥500-node repo without freezing (cap + collapse default verified).
- Added: every rendered edge's confidence is visually distinguishable at two tiers.
- Added: "explain this subgraph" answer cites only nodes present in the rendered slice.

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: graph render time @ N nodes ___ ms; `/repo-graph` p50 ___ ms

---

### Phase 5 — Chrome extension

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Chat about the repo you're looking at on github.com.

**Tasks**
- [ ] MV3 `manifest.json` (host_permissions: github.com; side panel)
- [ ] Vite + @crxjs build pipeline configured
- [ ] Content script: detect `owner/name` (+ ref) from GitHub page (`content/github_inject.ts`)
- [ ] Background service worker: lifecycle + API + message routing
- [ ] Side-panel chat UI (reuse web chat patterns)
- [ ] Popup: "index this repo" quick action
- [ ] Shared typed API client wired (`extension/src/lib/api.ts`)
- [ ] Auto `/index-repo` on open (reuse if READY) + status reflection
- [ ] CORS / host permissions to backend verified
- [ ] Non-default-ref detection handling
- [ ] Manual E2E: open panel on a GitHub repo → auto-index → chat

**Exit criteria**
- _(verbatim)_ On any GitHub repo page, open the side panel and chat; un-indexed repos auto-index then become chattable.
- Added: service worker survives idle/suspend without losing the active repo session.
- Added: extension reuses an already-indexed repo's `repo_id` (no duplicate index).
- Added: correct repo detected on `/tree/<branch>` and `/blob/...` URLs, not just root.

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: panel-open → chat-ready ___ s (cached repo)

---

### Phase 6 — CLI tool

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Terminal-native workflow; cleanest consumer of `core` directly.

**Tasks**
- [ ] Typer app entry point `archintel` (`cli/archintel_cli/main.py`)
- [ ] Top-level options: `--provider`, `--api`/`--local`
- [ ] Dual-mode client: server HTTP **or** in-process `core` (`client.py`)
- [ ] `archintel index <url>` command
- [ ] `archintel status <repo>` command
- [ ] `archintel chat <repo>` REPL (streamed tokens)
- [ ] `archintel gaps <repo>` (Rich table, filters)
- [ ] `archintel graph <repo> [--export dot|json]`
- [ ] Rich rendering helpers (tables/trees/progress) (`render.py`)
- [ ] Pip-installable packaging (tree-sitter + Chroma bundled)
- [ ] Integration test: `index` then `chat` in both modes
- [ ] Manual E2E: full local (no server) index + chat

**Exit criteria**
- _(verbatim)_ `archintel index <url>` then `archintel chat <repo>` works both against a server and fully local/in-process; `gaps`/`graph` render usefully.
- Added: in-process mode imports `core` with **no** running backend and no FastAPI dependency loaded.
- Added: `--export dot` output renders in Graphviz without manual fixes.
- Added: `pip install` of the CLI succeeds on a clean env (darwin + linux).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: cold `index` (local mode) ___ s; install size ___ MB

---

### Phase 7 — Gemini + Ollama providers

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Resilience, cost control, and offline capability via the fallback chain.

**Tasks**
- [ ] `GeminiProvider` (complete + stream + capabilities) (`providers/gemini.py`)
- [ ] `OllamaProvider` LLM (complete + stream) (`providers/ollama.py`)
- [ ] `OllamaProvider`/local embedding provider (sentence-transformers)
- [ ] `FallbackLLMProvider`: ordered chain + retry/backoff (`providers/fallback.py`)
- [ ] Retryable-error classification (timeout/5xx/rate-limit) drives advance
- [ ] `provider_used` / `model_used` reported in responses
- [ ] Per-request `provider` override honored
- [ ] Per-deployment provider pinning (config; e.g. local-only)
- [ ] `capabilities()` consulted for context window / tools per provider
- [ ] Embedding-model guard: collection pinned to one `embedding_model`
- [ ] `GET /providers` endpoint (configured providers + capabilities)
- [ ] Unit tests: fallback advances on simulated failures
- [ ] Integration test: fully-offline (Ollama + local embeddings) index + chat

**Exit criteria**
- _(verbatim)_ Killing Claude credentials transparently falls back to Gemini then Ollama; a fully-offline run (Ollama + local embeddings) indexes and chats with zero external calls.
- Added: fallback advance adds < configured timeout budget of latency and is logged with reason.
- Added: switching embedding model creates a new collection rather than mixing vectors.
- Added: offline run asserted to make zero outbound network calls (network sandbox in test).

**Blockers / notes**
- _(blank)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: fallback overhead ___ ms; Ollama answer p50 ___ ms; local embed throughput ___ chunks/s

---

### Phase 8 — SynapseOS memory module interface

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Expose ArchIntel as a codebase memory module SynapseOS can consume.

**Tasks**
- [ ] `MemoryModule` adapter over `core.engine`
- [ ] `index(repo_url, ref) -> repo_id`
- [ ] `recall(repo_id, query) -> StructuredRecall` (chunks + graph slice + gaps + citations)
- [ ] `status(repo_id)` / `forget(repo_id)`
- [ ] `StructuredRecall` model (non-prose, graph-shaped payload)
- [ ] Conform to SynapseOS memory-provider contract
- [ ] Provider-routing handoff: host supplies LLM/embeddings/keys
- [ ] Local-first defaults (Ollama + local embeddings) for self-host
- [ ] Adapter kept thin: no logic beyond translation (layering verified)
- [ ] Auth/key delegation from host
- [ ] Integration test: register → index → recall returns structured payload
- [ ] Integration test: fully-local SynapseOS-style config

**Exit criteria**
- _(verbatim)_ SynapseOS registers ArchIntel as a memory source, indexes a repo, and `recall()` returns structured chunks+graph+gaps usable by host agents; runs fully local when configured.
- Added: `MemoryModule` has zero imports from `api/`, `web/`, or any server framework.
- Added: `recall()` returns a typed structured object (not a prose string) including a graph slice and gaps.
- Added: a host-supplied provider fully overrides ArchIntel's default provider chain.

**Blockers / notes**
- _(blank — track SynapseOS contract version coupling here)_

**Phase metrics**
- Files created: ___  ·  Tests written: ___  ·  Tests passing: ___
- Benchmarks: `recall()` p50 ___ ms; payload size ___ KB

---

### Phase 2.5 — Cost tracking (basic) · [doc 20](20-cost-tracking.md)

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Make LLM/embedding spend visible as soon as the first paid feature (chat) exists.

**Tasks**
- [ ] `cost_events` SQLite table + migration ([doc 20 §20.3](20-cost-tracking.md#203-cost-tracking-data-model))
- [ ] `config/pricing.yaml` pricing table (provider→model→rates, `effective_date`)
- [ ] Provider-wrapper metering around `complete`/`stream`/`embed` (structural, can't be skipped)
- [ ] `estimated_cost_usd` computed from pricing at event time
- [ ] `ChatResponse.usage.estimated_cost_usd` populated
- [ ] `RepoStatus.index_cost_usd` populated
- [ ] Aggregation views: `cost_by_repo`, `cost_by_user`, `cost_by_day`
- [ ] Local ops (Ollama/local embed) flagged `local:true`, cost 0
- [ ] Unit test: metering records one event per provider call

**Exit criteria**
- Every LLM + embedding call appends exactly one `cost_event`.
- `/chat` responses carry a non-null `estimated_cost_usd`; index cost shown on status.
- Pricing change in `pricing.yaml` does not rewrite historical event costs.

**Blockers / notes** — _(blank)_
**Phase metrics** — Files: ___ · Tests: ___ · Passing: ___ · cost-event overhead per call: ___ ms

---

### Phase 3.5 — Repo health score · [doc 17](17-repo-health-score.md)

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Roll the gap layer into a single trackable 0–100 score + four sub-scores.

**Tasks**
- [ ] `repo_health_scores` SQLite table (time-series, `commit_sha`) + migration
- [ ] Sub-score computation: test / doc / staleness / dead-code ([doc 17 §17.2](17-repo-health-score.md#172-score-formula))
- [ ] Overall weighted score + sub-score renormalization for null cases (edge cases §17.2.3)
- [ ] Score computed in the post-index gap pass (no new pipeline stage)
- [ ] `GET /repo-health/{repo_id}` (sub-scores + trend + draggers)
- [ ] `GET /repo-health/{repo_id}/badge` → SVG (color tiers; private-repo badge token)
- [ ] Web: health card + sub-score breakdown + "what's dragging this down" deep-links
- [ ] Web: trend sparkline from score history
- [ ] Unit test: formula incl. empty-repo / no-exports / no-tests edge cases

**Exit criteria**
- Score + four sub-scores computed and stored on every index/re-index.
- Badge renders with correct color tier; private badge requires a token.
- Each sub-score's "draggers" deep-link to the matching `/repo-gaps` filter.

**Blockers / notes** — _(blank)_
**Phase metrics** — Files: ___ · Tests: ___ · Passing: ___ · sample repo overall score: ___

---

### Phase 9 — Diff-aware chat + webhook re-index · [docs 16](16-diff-aware-chat.md)/[18](18-webhook-reindex.md)

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** PR-review intelligence (blast radius, gap delta) + auto re-index on push.

**Tasks — diff-aware chat ([doc 16](16-diff-aware-chat.md))**
- [ ] PR-URL + base/head-SHA diff fetch (GitHub API / `git diff`)
- [ ] Diff-hunk → chunk mapping (line-span overlap; multi-chunk hunks; new files)
- [ ] Ephemeral diff overlay (CHANGED before/after, ADDED in-memory, never persisted)
- [ ] Overlay call-graph delta (partial re-resolution, reads persistent `called_by`)
- [ ] Blast-radius analysis (direct/indirect callers + caller test coverage)
- [ ] Gap delta (introduced / resolved vs base gap set)
- [ ] `POST /diff-chat` endpoint (+ `diff_stats`, `blast_radius_summary`, `gap_delta`)
- [ ] Citations carry `change_status` (added/changed/deleted/unchanged)
- [ ] Extension: PR detection + "PR Review" tab + gap-delta badge
- [ ] Integration test: PR with a new untested function surfaces an introduced gap

**Tasks — webhook re-index ([doc 18](18-webhook-reindex.md))**
- [ ] `POST /webhooks/github` endpoint (ping/push/pull_request)
- [ ] HMAC-SHA256 signature validation (constant-time), per-repo secret encrypted
- [ ] Push handler: tracked-branch + registered-repo gating; ignore unregistered
- [ ] Async diff re-index from `before..after`; full fallback on unknown base
- [ ] Concurrent webhook coalescing (keep latest SHA; queue not drop)
- [ ] Optional IP allowlist + payload size limit + webhook rate limit
- [ ] `reindex_reason="webhook"` surfaced in status/UI
- [ ] Optional outbound health-delta notification (Slack/Discord)
- [ ] Integration test: valid signed push → diff re-index; forged sig → 401 + audited

**Exit criteria**
- `POST /diff-chat` returns blast radius + gap delta for a real PR; gaps introduced/resolved are correct vs base.
- Diff overlay never mutates the persistent index/graph/gaps (verified).
- Valid signed `push` triggers a diff re-index; forged signature rejected `401` + audited; concurrent pushes coalesce to latest SHA; unregistered-repo push ignored.

**Blockers / notes** — _(blank)_
**Phase metrics** — Files: ___ · Tests: ___ · Passing: ___ · diff-chat p50: ___ ms · webhook→reindex-start: ___ ms

---

### Phase 10 — Multi-repo support + NL graph queries · [docs 13](13-multi-repo.md)/[19](19-nl-graph-queries.md)

**Status:** ⬜ NOT STARTED  ·  **Start:** ______  ·  **End:** ______
**Goal:** Query across a group of repos (cross-repo call graph) + ask the graph in natural language.

**Tasks — multi-repo ([doc 13](13-multi-repo.md))**
- [ ] `RepoGroup` model + `repo_groups` + `repo_group_members` tables
- [ ] Embedding-model uniformity enforced across group members
- [ ] ChromaDB fan-out query over member collections + merge/rerank (dominance penalty)
- [ ] `cross_repo_edges` table (kind/confidence/evidence, group-scoped)
- [ ] Cross-repo edge detectors: http_call / grpc / import_dep / event_topic / shared_symbol
- [ ] Group-qualified symbol paths (`repo_id::symbol_path`); no cross-repo name resolution
- [ ] `POST /repo-groups` + add/remove member (recompute cross-repo edges)
- [ ] `POST /chat` accepts `repo_group_id`; citations carry `repo_id`/`repo_name`
- [ ] `GET /repo-groups/{id}/graph` (repos as containers, cross-repo edges flagged)
- [ ] `GET /repo-groups/{id}/gaps` (per-repo breakdown + cross-service consistency findings)
- [ ] Integration test: cross-service "how does A call B" returns a cross-repo edge answer

**Tasks — NL graph queries ([doc 19](19-nl-graph-queries.md))**
- [ ] Graph-query intent classifier (DEPENDENCY/CALLEES/CENTRALITY/SUBGRAPH/FULL)
- [ ] Focus extraction (concept → hub via similarity×centrality)
- [ ] Direction + depth inference from phrasing/scope words
- [ ] `POST /graph-query` → `GraphSlice` + `query_interpretation` (+ alternatives)
- [ ] Low-confidence → return interpretation for confirmation (no blind execute)
- [ ] Web: NL search bar + editable interpretation chip + disambiguation + "explain subgraph"
- [ ] Integration test: "what depends on X" resolves to in-direction callers of the X hub

**Exit criteria**
- A group answers a cross-service question with provenance-tagged citations from ≥2 repos.
- Group is a non-breaking overlay: every member repo still works as a standalone single-repo index ([doc 13 §13.6](13-multi-repo.md#136-phase-placement--non-breaking-design)).
- NL graph query produces the correct structured params for each intent class; low-confidence focus asks for confirmation.

**Blockers / notes** — _(blank)_
**Phase metrics** — Files: ___ · Tests: ___ · Passing: ___ · group fan-out query p50: ___ ms · cross-repo edges built: ___

---

## 3. Cross-cutting checklist

Applies across all phases. Re-verify per phase; note the phase where each was last confirmed.

- [ ] Layering rule enforced (`core/` has no FastAPI imports) — _last verified: phase ____
- [ ] `shared/schema/openapi.json` regenerated after any API change
- [ ] `shared/ts` types regenerated after `openapi.json` changes (drift check green)
- [ ] All new Pydantic models have unit tests
- [ ] All new endpoints have integration tests
- [ ] Structured logs added to every new pipeline stage
- [ ] `.env.example` updated when new config keys are added
- [ ] README updated when new commands or interfaces are added
- [ ] New dependencies recorded in [Tech Stack](08-tech-stack.md) with version + reason
- [ ] CI green (lint · mypy · unit · integration · type-drift)
- [ ] Cost tracking events logged for every LLM + embedding call ([doc 20](20-cost-tracking.md))
- [ ] Chunking quality metrics computed and stored after every index ([doc 21](21-chunking-quality-metrics.md))
- [ ] Security: webhook signatures validated before processing ([doc 18 §18.5](18-webhook-reindex.md#185-security))
- [ ] Eval baselines updated after every phase completion ([doc 11 §11.6](11-eval-framework.md#116-regression-tracking))
- [ ] Repo content sanitized before prompt assembly (prompt-injection defense, [doc 14 §14.5](14-security.md#145-prompt-injection-via-repo-content))
- [ ] User/owner isolation enforced at the data-access layer for any new store query ([doc 14 §14.3](14-security.md#143-multi-user-data-isolation))

---

## 4. Dependency map (live view)

Annotate node status as phases progress (⬜/🔄/✅/❌). Mirrors [Phase Plan §dependency graph](07-phase-plan.md#dependency-graph-of-phases).

```
        ⬜P0 ──> ⬜P1 ──> ⬜P2 ──> ⬜P2.5 (cost tracking; needs chat)
                            │       └─> ⬜P3 ──> ⬜P3.5 (repo health; needs gaps)
                            │                      └─> ⬜P4 ──> ⬜P10-NLgraph
                            │
                            ├──> ⬜P5   (extension; needs chat from P2/P3)
                            │       └─> ⬜P9 (diff-aware chat + webhook; needs P5+P3+doc12)
                            │
                            └──> ⬜P6   (CLI; needs core through P3)
        ⬜P0 ───────────────────────> ⬜P7   (providers; can land after P2)
        ⬜P3 + ⬜P6 + ⬜P7 ──────────> ⬜P8   (SynapseOS module)
        ⬜P8 ───────────────────────> ⬜P10  (multi-repo; overlay on stable single-repo core)
```

**Critical path:** P0 → P1 → P2 → P3 (the two differentiators) is the spine; P2.5/P3.5 are thin layers riding their neighbors; P4/P5/P6 fan out; P7 feeds P8. **P9** (diff-aware + webhook) depends on the call graph/gaps (P3), the extension (P5), and the re-index strategy ([doc 12](12-reindex-strategy.md)). **P10** (multi-repo + NL graph) is last — it overlays a *stable* single-repo core (P0–P8) and the graph renderer (P4). A block on P3 still blocks the most downstream value.

---

## 5. Decision log

Architectural decisions made *during implementation* that deviate from or extend the docs. Add a row whenever code diverges from documentation; if the decision is durable, also update the relevant doc and note it in **Impact on docs**.

| Date | Phase | Decision | Reason | Impact on docs |
|---|---|---|---|---|
| _(example)_ | _0_ | _Use `pygit2` instead of GitPython for blame_ | _Perf on large repos_ | _Update Tech Stack §8.1_ |
| 2026-06-04 | 12 | **Chunk identity = three-part** (`chunk_id` storage key + `content_hash` + `logical_id`), with SimHash near-duplicate fingerprint for rename/move detection | Naive `content_hash` diff loses edges/embeddings on rename/move/refactor; fingerprint lets edges + vectors survive refactors | [doc 12 §12.2](12-reindex-strategy.md#122-chunk-identity-strategy) |
| 2026-06-04 | 12 | **Partial-vs-full graph re-resolution threshold = 0.30** churn fraction | Below it partial wins; above it the affected-neighborhood closure fans out to most of the graph, so full rebuild is simpler+cheaper | [doc 12 §12.4.2](12-reindex-strategy.md#124-call-graph-partial-invalidation) |
| 2026-06-04 | 3.5 | **Health-score weights 0.35/0.25/0.25/0.15** (test/doc/staleness/dead-code); null sub-scores renormalize | Test coverage is the biggest risk → highest weight; dead-code detector is noisiest → lowest; renormalize so null ≠ 0 | [doc 17 §17.2](17-repo-health-score.md#172-score-formula) |
| 2026-06-04 | 3 | **Gap injection: 80/15/5 context budget; ≤5 gaps (high-conf) / ≤3 (low-conf)**; gaps append after code, never displace | Absence signals must never crowd out code; caps keep prompts bounded ([cost](20-cost-tracking.md)) | [doc 09 §9.2](09-negative-retrieval-deep-dive.md#92-gap-injection-budget) |
| 2026-06-04 | 3 | **Intent gap-injection thresholds: hard 0.50 / soft 0.30; adjacency-gate density 0.30** | Recall-over-precision for gap context, paid for with honest low-confidence labeling | [doc 09 §9.1.3](09-negative-retrieval-deep-dive.md#913-the-injection-threshold) |
| 2026-06-04 | 5/9 | **Extension cache TTLs:** chat 24h · gaps 7d (aligned to gap freshness) · graph 7d · repo-status 5min · health 7d; stale data shown, never dropped | Stale data beats no data in degraded mode; TTLs control the "stale" badge, not deletion | [doc 15 §15.2.3](15-chrome-extension-offline.md#152-local-cache-design) |
| 2026-06-04 | 2.5 | **Cost cap defaults:** `MAX_INDEX_COST_USD=5.00` · `MAX_USER_MONTHLY_USD=50.00` · warn at 80%; unlimited in local/single-user | Caps matter only in multi-user/SaaS; local users pay their own provider bill | [doc 20 §20.5](20-cost-tracking.md#205-cost-caps) |
| 2026-06-04 | 2.5 | **Per-operation model tiering:** chat=opus/sonnet, gap-detect/classification=haiku/flash, eval-judge=configurable | Route high-volume cheap ops to cheap models; reserve top model for the answer — biggest cost lever | [doc 20 §20.6.1](20-cost-tracking.md#206-cost-optimization-strategies) |
| 2026-06-04 | 10 | **RepoGroup is an overlay, not a merge** (per-repo collections kept; fan-out query; separate `cross_repo_edges`); group members must share an embedding model | Preserves single-repo isolation/re-index/delete; vectors only comparable within one embedder | [doc 13 §13.2](13-multi-repo.md#132-architecture-changes-needed)/[§13.6](13-multi-repo.md#136-phase-placement--non-breaking-design) |
| 2026-06-04 | 10 | **Cross-repo call edges are low-confidence + kind-tagged**; never created by name-matching across repos | HTTP/topic calls can't be statically resolved; name collisions across services are unrelated | [doc 13 §13.4](13-multi-repo.md#134-cross-repo-call-graph) |
| 2026-06-04 | 9 | **Unauthorized repo access returns `404`, not `403`**; webhook ignores unregistered repos | Avoid leaking existence of private repos; prevent webhook-driven cost abuse | [doc 14 §14.3.3](14-security.md#143-multi-user-data-isolation)/[doc 18 §18.3.1](18-webhook-reindex.md#183-webhook-endpoint) |
| 2026-06-04 | 8 | **`recall()` returns structured context, not prose** (`StructuredRecall`); adapter delegates to `core.engine` only | Host agents need graph-shaped memory + a thin, framework-free seam (layering rule) | [doc 22 §22.2](22-synapseos-memory-module.md#222-memory-provider-contract) |
|  |  |  |  |  |

---

## 6. Known risks log

Consolidated from every phase's "Risks" in the [Phase Plan](07-phase-plan.md). Update **Status** as risks are mitigated/resolved.

| Phase | Risk | Mitigation | Status |
|---|---|---|---|
| 0 | ChromaDB persistence/config issues | Pin Chroma version; embedded-mode smoke test in CI | open |
| 0 | Cloning large repos blows disk/time | Size cap + shallow clone + per-SHA cache | open |
| 1 | tree-sitter grammar/build packaging across platforms | Pin grammar versions; build on CI (linux) + local (darwin) | open |
| 1 | Arrow-function / anonymous naming in JS/TS | Name from binding; fall back to positional symbol_path | open |
| 1 | Oversize chunk handling | Statement-boundary split sharing symbol_path | open |
| 2 | SSE plumbing through Next.js | Use fetch-event-source; heartbeat; reconnect test | open |
| 2 | Context-window budgeting overflow | Code-first fill + headroom reserve (doc 09 §9.2) | open |
| 2 | Citation → source mapping UX | Stable line spans on chunks; click-through test | open |
| 3 | Resolver precision for dynamic languages | Confidence scores + retain external edges; eval harness | open |
| 3 | Gap false-positive rate | Per-detector eval; tunable weights; low-conf labeling | open |
| 4 | Graph layout performance on large repos | Node cap + module collapse default + virtualization | open |
| 5 | MV3 service-worker lifecycle | Persist session; re-detect repo on wake | open |
| 5 | Cross-origin to backend | Host permissions + CORS config; verified in E2E | open |
| 5 | Detecting non-default refs | Parse `/tree`/`/blob` URLs for branch | open |
| 6 | Packaging tree-sitter + Chroma for pip | Bundle wheels; clean-env install test (darwin+linux) | open |
| 6 | In-process Chroma path config | Explicit persist dir in local mode | open |
| 7 | Provider capability differences (window/tools) | `capabilities()` consulted before prompt build | open |
| 7 | Embedding-model mismatch across providers | Per-collection `embedding_model` guard | open |
| 8 | SynapseOS contract churn | Keep adapter thin; isolate coupling to this module | open |
| 8 | Auth/key delegation from host | Host-supplied provider override path tested | open |
| 2.5 | Provider pricing drifts → wrong cost estimates | Versioned `pricing.yaml` with `effective_date`; store cost at event time ([doc 20 §20.2](20-cost-tracking.md#202-cost-model-per-provider)) | open |
| 3 | LLM-as-judge rating drift / self-bias | Judge ≠ answerer; temp 0; version-pinned rubric; deterministic line-verify ([doc 11 §11.4.3](11-eval-framework.md#114-answer-quality-metrics-llm-as-judge)) | open |
| 3 | Golden ids invalidated when fixture re-pinned | `regen_golden_ids.py` fails loudly on unresolved expected ids ([doc 11 §11.2.5](11-eval-framework.md#1125-adding-new-entries-as-the-system-evolves)) | open |
| 3.5 | Health score gamed by stub docstrings | `nontrivial()` doc check rejects empty/placeholder; reuse `UNDOCUMENTED` triviality rule ([doc 17 §17.2.1](17-repo-health-score.md#172-score-formula)) | open |
| 9 | Rename misread as delete+add → lost edges/vectors | SimHash fingerprint + confidence; ambiguous → fall back to delete+add ([doc 12 §12.2.3](12-reindex-strategy.md#123-similarity-fingerprint-for-probable-renamesmoves)) | open |
| 9 | Diff overlay pollutes the persistent index | Overlay is in-memory/ephemeral; GC'd at session end; verified non-mutating ([doc 16 §16.3](16-diff-aware-chat.md#163-diff-scoped-index-ephemeral-overlay)) | open |
| 9 | Forged webhook triggers re-index (cost abuse) | HMAC-SHA256 constant-time validation; ignore unregistered repos; optional IP allowlist ([doc 18 §18.5](18-webhook-reindex.md#185-security)) | open |
| 9 | Webhook storm (rapid pushes) overloads indexing | Per-repo serialization; coalesce queued webhooks to latest SHA ([doc 18 §18.4.1](18-webhook-reindex.md#184-re-index-behavior-on-push)) | open |
| 10 | Group fan-out latency / one chatty repo dominates context | Parallel collection queries; dominance penalty rerank ([doc 13 §13.3](13-multi-repo.md#133-cross-repo-retrieval)) | open |
| 10 | Cross-repo edges falsely resolved by name | Only kind-specific detectors create them; low confidence; group-qualified symbol paths ([doc 13 §13.4](13-multi-repo.md#134-cross-repo-call-graph)) | open |
| 10 | NL graph query resolves wrong focus | Confidence gate → return interpretation + alternatives for confirmation, no blind execute ([doc 19 §19.4.1](19-nl-graph-queries.md#194-api-extension)) | open |
| all | Token/secret leakage (logs, DB, errors) | AES-256-GCM encryption at rest + structlog redaction filter ([doc 14 §14.2](14-security.md#142-github-token-handling)) | open |
| all | Prompt injection via repo content | Untrusted-data framing + sanitization pass flags/fences suspicious chunks ([doc 14 §14.5](14-security.md#145-prompt-injection-via-repo-content)) | open |
| all | Cross-user private-repo exposure | Owner-namespaced collections; data-access-layer isolation; `404` on unauthorized ([doc 14 §14.3](14-security.md#143-multi-user-data-isolation)) | open |
| all | Low call-resolution rate silently degrades retrieval | Chunking quality metrics + warnings in `/repo-status`; cross-referenced in eval ([doc 21](21-chunking-quality-metrics.md)) | open |

---

_End of tracker. Keep `Last updated` and the status table in sync on every edit._
