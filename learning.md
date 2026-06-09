<div align="center">

# 📓 ArchIntel — The Learning Guide

**Understand every part of this codebase: what each piece is, why it exists, why it's built this way, and why *not* the obvious alternative.**

Structured **basic → advanced**, with an **interview Q&A** section at the end. If you read one document to "get" ArchIntel, read this one.

</div>

---

## How to read this

- **Part 1 — Big ideas**: the concepts the whole system is built on. Start here if "RAG / embeddings / AST / call graph" aren't second nature yet.
- **Part 2 — File-by-file tour**: walk the repo, directory by directory. Each entry: *what it is · why it exists · why not the alternative*.
- **Part 3 — Deep dives**: the five things that make ArchIntel interesting, end to end.
- **Part 4 — Interview Q&A**: ~30 questions from fundamentals to architecture trade-offs, with answers.

---

# Part 1 — The big ideas

### 1.1 The problem
You have a repository. You want to *ask it questions* — "how does auth work?", "what calls this?", "what's untested?". A plain LLM hasn't seen your private code and has a limited context window, so you can't just paste the repo in.

### 1.2 RAG, in one paragraph
**Retrieval-Augmented Generation**: store pieces of your data as **embeddings** (vectors that capture meaning) in a **vector database**. At question time, embed the question, find the nearest pieces by cosine similarity, paste *those* into the prompt, and let the LLM answer from them. The model stays grounded in *your* data and cites it.

### 1.3 Where naive RAG fails on code — and ArchIntel's three answers

1. **Chunking.** Splitting code every N lines cuts functions in half and destroys meaning. → **AST chunking**: parse the code and make each *function / class / method* a chunk, with its signature, docstring, decorators, and call sites intact.

2. **Isolated chunks.** Similarity finds *a* function but not the ones it calls or that call it. → **Call graph**: build the who-calls-whom graph; at query time, expand retrieval along call edges so the answer sees the neighborhood.

3. **You can only find what exists.** Similarity can never surface the *absence* of something — a function with no test, a doc that drifted. → **Negative retrieval (gap detection)**: analyze structure to find what's missing. **This is the moat** — it's not a search at all, it's a set of structural analyses.

### 1.4 The one rule that shapes the whole codebase: *layering*
The brain (`core/`) imports **no web framework**. FastAPI, the CLI, the SynapseOS adapter all depend on `core`; `core` depends on none of them. Enforced by `import-linter` in CI. Consequence: the engine is reusable in-process (CLI, SynapseOS) *and* over HTTP (web, extension) with no duplication — fix a bug once, it's fixed everywhere.

---

# Part 2 — File-by-file tour

> Convention below: **What** · **Why** · **Why not the alternative**.

## 2.1 `backend/archintel/core/` — the engine (framework-free)

This is the whole brain. Nothing here imports FastAPI.

### `engine.py` — `ArchIntelEngine`
- **What:** the single façade every interface talks to: `index`, `chat`, `gaps`, `graph_slice`, `diff_chat`, `recall`, `create_group`, … It wires providers + stores + pipeline + retriever + orchestrator from a `Settings`.
- **Why:** one place that composes everything → interfaces stay thin, logic isn't duplicated.
- **Why not** put logic in the FastAPI routes? Then the CLI/SynapseOS would have to re-implement it or spin up HTTP. The façade + layering rule is what makes four interfaces cheap.

### `models/` — Pydantic v2, the single data layer
- **What:** every shape — `Chunk`, `Gap`, `GraphSlice`, `Citation`, `RepoStatus`, `StructuredRecall`, … one definition each.
- **Why:** the *same* model serializes to the API response, to Chroma metadata, and (via `scripts/gen_types.py`) to TypeScript. Define once, used three ways; a drift check fails CI if backend and frontend diverge.
- **Why not** separate DTOs per layer? Triple the maintenance and a constant source of frontend/backend mismatch.
- **Idiom:** enums are `(str, Enum)` so they're JSON-friendly and TS becomes a clean union type.

### `ingestion/` — the indexing pipeline
- `cloner.py` — shallow-clones a GitHub URL to a pinned SHA, or uses a **local path in place** (no clone). *Why local paths:* index the repo you're editing; also makes tests + offline use need no network.
- `discovery.py` — walks files, applies include/exclude + size caps. *Why caps:* a runaway repo shouldn't OOM or cost a fortune to embed.
- `pipeline.py` — orchestrates `clone → discover → chunk → graph → embed → gaps+health`, writing progress to the registry at each stage. *Why one pipeline:* every interface indexes identically.

### `chunking/` — turning source into chunks
- `python_chunker.py` — stdlib `ast`; one chunk per function/method/class + a module chunk for top-level code. Extracts docstring, decorators, signature, imports, export/entrypoint flags, raw call sites, **base classes** (for contract-drift). Oversized functions are **split at statement boundaries** into `#partN` continuations — the primary keeps the signature + all call sites so the graph still treats it as one node.
- `treesitter_chunker.py` — JS/TS via tree-sitter; degrades gracefully if grammars don't load.
- `doc_chunker.py` / `naive.py` — markdown; last-resort window chunker so *some* chunk always exists.
- `registry.py` — picks the chunker for a path (python → tree-sitter → doc → naive).
- **Why a registry of chunkers behind a `Chunker` protocol:** adding a language = add one class, register it; the engine never changes. (One of the three documented extension points.)
- **Why `ast` for Python but tree-sitter for JS/TS:** `ast` is exact, zero-dep, ships with Python; for everything else tree-sitter gives uniform, fast, error-tolerant parsing.

### `graph/` — the call graph
- `symbols.py` → `resolver.py` → `builder.py` → `store.py`: collect defined symbols, resolve raw call-site names to chunk ids, build nodes+edges with metrics (in/out-degree, centrality, `has_test`), persist to SQLite.
- `traversal.py` / `expander.py` — BFS the graph; at query time pull neighbors of matched chunks into context (`via=graph`).
- `slice.py` — export a **module-level** (files collapsed) or **symbol-level** (focused N-hop) `GraphSlice` for visualization; `include_external` synthesizes stdlib/3rd-party nodes.
- `nlquery.py` — translate a natural-language question into graph params (intent + focus + direction + depth).
- **Why resolve by short name with ambiguity guards** (not full static analysis): exact call resolution is undecidable in dynamic languages; a fast, honest heuristic that *skips* ambiguous matches beats a slow, wrong one.

### `gaps/` — negative retrieval (the moat)
- `base.py` — `GapContext` (precomputed repo facts) + `RawGap`; the `GapDetector` protocol (`name/family/version/detect`).
- `coverage.py`, `consistency.py`, `staleness.py` — the ten detectors.
- `scorer.py` — combines type-weight + impact + recency + confidence into a 0–1 score, buckets severity, dedupes.
- `runner.py` — runs all detectors over a repo's chunks.
- **Why a detector protocol + scorer split:** add a detector = one class (extension point #2); scoring/ranking stays consistent and honest (heuristic detectors are confidence-capped so they rank below exact ones).
- **Why store gaps in SQLite** (not recompute per request): they're computed once at index time with the commit SHA, so `/repo-gaps` is instant and freshness is explicit.

### `retrieval/` — assembling context
- `retriever.py` — embed the query, vector-search Chroma, optionally graph-expand, hand to the assembler.
- `context.py` — pack hits into a token-budgeted prompt block (code-first), each rendered as a `[chunk:id]` block + a `Citation`.
- **Why a token budget + code-first fill:** prompts must stay bounded and code must never be crowded out by metadata.

### `reasoning/` — chat
- `intent.py` — classify a query (factual/relational/gap-shaped) from a keyword lexicon **+ embedding prototypes** (catches paraphrases with a semantic embedder).
- `gap_inject.py` — when a query is gap-shaped (or the retrieved code has gaps), inject relevant gaps + a **caller halo** (the gapped code's callers) into context.
- `chat.py` — the orchestrator: retrieve → (gap inject) → build prompt → stream from the LLM → meter cost.
- `prompts.py` — the versioned prompt templates.
- **Why classify intent at all:** so we only spend tokens injecting gaps when the question is actually about absence/quality — and never crowd out code for factual questions.

### `diff/` — diff-aware PR review
- `parser.py` (pure unified-diff parser) · `source.py` (git diff / `git show` / PR fetch) · `overlay.py` (map hunks → chunks: changed/added/deleted, **ephemeral, never persisted**) · `blast.py` (caller BFS + untested flagging) · `gapdelta.py` (gaps introduced vs resolved) · `answer.py` (change-grounded prompt).
- **Why an *ephemeral* overlay:** a PR is a hypothetical; it must never mutate the indexed base. The overlay re-chunks head content in memory and reads the graph/gaps read-only.

### `multirepo/` — groups
- `fanout.py` — query each member collection, merge with a **per-repo dominance penalty** so one big repo can't crowd out the others; tag citations with their repo.
- `crossedges.py` — infer cross-service edges (shared symbol, http-call heuristic) — leads, not resolved calls.

### `synapseos/` — the memory module
- `adapter.py` — `MemoryModule`: one delegation per method over `core.engine`. `recall()` returns **structured** chunks+graph+gaps (not prose) so a host agent reasons over it; `check_before_write()` is a pre-write consistency guardrail.
- `conventions.py` — infer naming/calling conventions + name conflicts for `check_before_write`.
- **Why an in-process adapter, not "just call the REST API":** structured Python objects (no JSON re-parsing), host-injected providers, guaranteed-offline, and a thin import of `core` instead of a network contract. It's the payoff of the layering rule.

### `providers/` — the LLM/embedding abstraction
- `base.py` — `LLMProvider` / `EmbeddingProvider` protocols + retryable/non-retryable error types.
- `claude.py`, `groq.py`, `gemini.py`, `ollama.py` — one per provider, all **httpx-based (no vendor SDKs)** for a uniform, lightweight surface.
- `fallback.py` — `FallbackLLMProvider`: try each in order, advance on error; for streaming, fail over **only before the first token**.
- `embeddings.py` — local hash embedder (zero-dep, offline) + sentence-transformers (semantic).
- `factory.py` — build a provider (or chain) from `Settings`.
- **Why protocols + factory:** swap or chain providers without touching the engine (extension point #3); a fully-offline run is just config.
- **Why no SDKs:** four SDKs = four dependency trees + four auth quirks; one `httpx` call shape per provider is simpler and keeps `core` light.

### `store/` — persistence
- `chroma.py` — embedded ChromaDB; **one collection per repo**, pinned to its embedding model.
- `registry.py` (repos), `gapstore.py`, `healthstore.py`, `coststore.py`, `groupstore.py`, `episodestore.py` — SQLite, WAL mode, `CREATE TABLE IF NOT EXISTS` self-heal.
- **Why one collection per repo, pinned to the embedder:** isolation + you can never mix vectors from two embedding models (which would make similarity meaningless). Switching embedder → new collection → re-index.
- **Why SQLite for everything else:** the graph/gaps/health are relational and small; one embedded file beats running Postgres for a local-first tool. (The registry is Alembic-managed; derived stores self-heal.)

## 2.2 `backend/archintel/api/` — FastAPI (thin)
- `main.py` builds the app + mounts routers under `/api/v1`; `routes_*.py` are **thin** — each validates input, calls one engine method, returns a model. `errors.py` maps exceptions to a consistent envelope; `deps.py` provides the singleton engine.
- **Why thin routes:** all logic is in `core` (testable without HTTP, reusable by the CLI/SynapseOS). A route should be ~5 lines.

## 2.3 `web/` — Next.js 14 app
- App Router pages per workspace tab (Chat/Health/Graph/Gaps); `lib/api.ts` typed client; `lib/types.ts` mirrors the generated TS types; React Query hooks; Cytoscape graph; shiki code highlighting.
- **Why a dev rewrite proxy** (`/api/* → 127.0.0.1:8000`): same-origin calls in dev (no CORS), and the prod URL is a single build-time env var.

## 2.4 `extension/` — Chrome MV3
- `manifest.ts` (crxjs) · content script (detect the repo from the URL) · stateless background worker · side-panel chat + **PR Review** tab · popup.
- **Why a stateless background worker + state in storage/IndexedDB:** MV3 evicts workers; rehydrating from storage makes respawn invisible. The IndexedDB cache powers offline/degraded mode.

## 2.5 `cli/` — Typer CLI
- `client.py` — dual-mode: `LocalClient` (in-process engine) or `ApiClient` (HTTP). `render.py` — Rich tables. `main.py` — commands.
- **Why dual-mode:** in-process is the cleanest `core` consumer (proves the layering rule, mirrors SynapseOS); HTTP is for a shared server.

## 2.6 Cross-cutting
- `shared/ts/` — TypeScript types **generated** from the backend; `scripts/gen_types.py --check` fails CI on drift.
- `scripts/` — `gen_types.py`, `eval_gaps.py` (gap-detector precision/recall harness), `tracker.py` (refreshes the phase tracker's metrics from real state).
- `docs/` — 29 design docs + the living phase tracker (the spec this was built against).
- `Makefile` — every dev command. `backend/pyproject.toml` — the import-linter contract lives here.

---

# Part 3 — Deep dives

### 3.1 The query lifecycle (chat)
```
question
  → embed(question)
  → Chroma vector search (top_k)                 # what exists, by similarity
  → graph-expand: pull callers/callees           # the neighborhood (via=graph)
  → classify intent (keyword + embedding)         # is this about absence/quality?
  → if gap-shaped/adjacent: inject gaps + caller halo
  → assemble token-budgeted prompt (code first)
  → stream from LLM (fallback chain)             # meter cost
  → answer + citations (file:line, via=…)
```

### 3.2 Why gap detection is the moat
Similarity answers "find code like X." It is *structurally incapable* of answering "find code that lacks a test" — absence has no embedding. ArchIntel computes that from structure: cross-reference the call graph (does a TEST node point here?), the symbol table (does this imported name still exist?), and timestamps (is this test older than the code it covers?). Three families — **coverage** (missing things), **consistency** (disagreeing things), **staleness** (outdated things) — ten detectors, scored honestly.

### 3.3 The fallback chain
`Claude → Gemini → Ollama`. Each provider maps HTTP errors to retryable/non-retryable. The chain advances on any failure (cross-provider, even a missing key for A is a reason to try B). Streaming only fails over **before the first token** — you can't un-send a partial answer. The chain reports which provider actually answered. Result: kill your Claude key and chat keeps working on Groq, transparently, with the reason logged.

### 3.4 Diff-aware review without mutating anything
A PR is hypothetical, so the overlay is **ephemeral**: parse the diff → find changed base chunks by old-side line overlap → re-chunk the *head* file content in memory for after-versions + added symbols → compute **blast radius** from the persisted graph (read-only) → compute **gap delta** by running detectors on the changed files and diffing against the stored gaps. Nothing is written. A new untested function shows up as an *introduced* `untested` gap.

### 3.5 One engine, four interfaces
Because of the layering rule, the web app (HTTP), the extension (HTTP), the CLI (in-process *or* HTTP), and SynapseOS (in-process) all sit on the same `ArchIntelEngine`. The CLI's `--local` mode and the SynapseOS `MemoryModule` import `core` directly and never load FastAPI — which is exactly what the `import-linter` contract guarantees.

---

# Part 4 — Interview Q&A (basic → advanced)

<details><summary><b>Basics</b></summary>

**Q. What is an embedding?** A fixed-length vector that encodes meaning, so "similar" texts have nearby vectors (high cosine similarity). It turns "find relevant code" into "find nearest vectors."

**Q. What is RAG?** Retrieval-Augmented Generation: retrieve relevant chunks from your data and put them in the prompt so the LLM answers from facts it can cite, not just its training.

**Q. Why a vector database (ChromaDB) and not a normal DB?** Normal DBs do exact/keyword lookups; a vector DB indexes embeddings for fast nearest-neighbor (semantic) search.

**Q. Why chunk by AST instead of every N lines?** Fixed windows cut functions in half and mix unrelated code, which wrecks both embedding quality and citation usefulness. AST chunks are coherent units (a whole function) with real metadata.

**Q. What's a citation here?** The `file:line` + symbol the answer used, plus *how* it was found (`via=vector|graph|gap`). It makes answers verifiable.
</details>

<details><summary><b>Design</b></summary>

**Q. What's the "layering rule" and why does it matter?** `core/` imports no web framework; clients depend on `core`. It lets one engine serve four interfaces with no duplication and makes the engine testable without HTTP. Enforced by `import-linter` in CI.

**Q. Why Pydantic models as the single data layer?** One definition serializes to the API, to Chroma metadata, and to generated TS — define once, drift-checked, no per-layer DTOs.

**Q. Why one Chroma collection per repo, pinned to an embedder?** Isolation between repos, and you can never mix vectors from two embedding models (which makes cosine meaningless). Changing embedder creates a new collection → re-index.

**Q. Why protocols for chunkers/detectors/providers?** They're the three extension points: add a language/detector/provider as one class without touching the engine.

**Q. How does re-indexing stay cheap?** `chunk_id` embeds a content hash, so an unchanged chunk keeps its id. The pipeline only embeds added/changed chunks and deletes removed ones.

**Q. Why httpx instead of vendor SDKs for providers?** One uniform call shape, one dependency, no four-SDK auth quirks — keeps `core` light and the providers symmetric.
</details>

<details><summary><b>Advanced</b></summary>

**Q. Why is gap detection impossible with pure vector search?** Absence has no embedding — you cannot search for "the test that doesn't exist." Gaps come from structural analysis (call graph + symbol table + timestamps), not similarity. That's the moat.

**Q. How does the call graph improve retrieval?** After vector search finds seed chunks, BFS the graph to pull their callers/callees into context (`via=graph`), so the answer sees the neighborhood — e.g. the helper a matched function calls.

**Q. How are gaps scored honestly?** `score = w·type_weight + w·impact + w·recency + w·confidence`, bucketed into severities. Heuristic detectors (orphan, drift) are confidence-capped so exact detectors (untested) rank above them — leads vs verdicts.

**Q. How does the fallback chain handle streaming?** It fails over only before the first token; once tokens are emitted it commits to that provider (you can't restart a half-sent answer). It advances on any `ProviderError`, including a missing key, and reports the winner.

**Q. How does diff-aware chat avoid corrupting the index?** The overlay is fully in-memory: re-chunk head content, read graph/gaps read-only, diff gaps against the stored set. Nothing is persisted; the base index is untouched.

**Q. How does multi-repo retrieval avoid one repo dominating?** Fan-out queries each member, then applies a per-repo dominance penalty (down-weight a repo's lower-ranked hits) and caps hits per repo before merging — citations stay provenance-tagged.

**Q. Why does the CLI have an in-process mode at all?** It's the cleanest consumer of `core` (no server, no FastAPI), it proves the layering rule, and it's the exact path the SynapseOS `MemoryModule` uses — so testing the CLI in-process also de-risks the embedding integration.

**Q. What does `recall()` return and why not a prose answer?** It returns `StructuredRecall` (chunks + graph slice + gaps + citations + episodes) and stops *before* LLM answer generation — so a host agent reasons over graph-shaped memory. That's what makes ArchIntel a memory *module*, not a chatbot.

**Q. How do you keep frontend and backend types in sync?** `scripts/gen_types.py` generates `shared/ts` + `openapi.json` from the live Pydantic models; `--check` fails CI if they drift from the committed copy.
</details>

---

<div align="center">

**You now understand ArchIntel end to end.** · Run it: [Operations Manual](docs/28-operations-manual.md) · Use it: [User Guide](docs/29-user-guide.md) · Architecture: [docs/02](docs/02-architecture.md) · The moat: [docs/09](docs/09-negative-retrieval-deep-dive.md)

</div>
