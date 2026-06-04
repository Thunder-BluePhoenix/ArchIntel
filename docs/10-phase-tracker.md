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

**Progress math:** 9 phases (0–8), each worth ~11.1%. A phase counts toward progress only when its status is ✅ COMPLETE (in-progress phases do not partially count, to keep the bar honest). Update the bar from the status table below: `filled = round(complete_count / 9 * 10)` blocks.

### Quick status summary

| Phase | Name | Status |
|---|---|---|
| 0 | Backend skeleton + ChromaDB + Claude + basic chunking | ⬜ NOT STARTED |
| 1 | Full AST parser (py + js/ts) + embedding pipeline | ⬜ NOT STARTED |
| 2 | Chat endpoint + web UI | ⬜ NOT STARTED |
| 3 | Call graph + gap detector | ⬜ NOT STARTED |
| 4 | Architecture visualization | ⬜ NOT STARTED |
| 5 | Chrome extension | ⬜ NOT STARTED |
| 6 | CLI tool | ⬜ NOT STARTED |
| 7 | Gemini + Ollama providers | ⬜ NOT STARTED |
| 8 | SynapseOS memory module interface | ⬜ NOT STARTED |

**Legend:** ⬜ NOT STARTED · 🔄 IN PROGRESS · ✅ COMPLETE · ❌ BLOCKED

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

---

## 4. Dependency map (live view)

Annotate node status as phases progress (⬜/🔄/✅/❌). Mirrors [Phase Plan §dependency graph](07-phase-plan.md#dependency-graph-of-phases).

```
        ⬜P0 ──> ⬜P1 ──> ⬜P2 ──> ⬜P3 ──> ⬜P4
                            │
                            ├──> ⬜P5   (extension; needs chat from P2/P3)
                            │
                            └──> ⬜P6   (CLI; needs core through P3)
        ⬜P0 ───────────────────────> ⬜P7   (providers; can land after P2)
        ⬜P3 + ⬜P6 + ⬜P7 ──────────> ⬜P8   (SynapseOS module)
```

**Critical path:** P0 → P1 → P2 → P3 (the two differentiators) is the spine; P4/P5/P6 fan out from it; P7 feeds P8; P8 closes the loop. A block on P3 blocks the most downstream value.

---

## 5. Decision log

Architectural decisions made *during implementation* that deviate from or extend the docs. Add a row whenever code diverges from documentation; if the decision is durable, also update the relevant doc and note it in **Impact on docs**.

| Date | Phase | Decision | Reason | Impact on docs |
|---|---|---|---|---|
| _(example)_ | _0_ | _Use `pygit2` instead of GitPython for blame_ | _Perf on large repos_ | _Update Tech Stack §8.1_ |
|  |  |  |  |  |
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

---

_End of tracker. Keep `Last updated` and the status table in sync on every edit._
