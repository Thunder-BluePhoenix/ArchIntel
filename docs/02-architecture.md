# 2. Architecture

## 2.1 System components

ArchIntel is a monorepo with one **core engine** consumed by three **clients** and one **embedding/storage backend**.

```
                          ┌──────────────────────────────────────────────┐
   Clients                │                  CLIENTS                       │
                          │  ┌──────────┐  ┌────────────────┐  ┌────────┐ │
                          │  │ Web app  │  │ Chrome extension│  │  CLI   │ │
                          │  │ (Next.js)│  │  (MV3)          │  │(Typer) │ │
                          │  └────┬─────┘  └───────┬────────┘  └───┬────┘ │
                          └───────┼────────────────┼───────────────┼──────┘
                                  │   HTTP / JSON (FastAPI surface) │
                          ┌───────┴────────────────┴───────────────┴──────┐
   API layer              │                FastAPI app                     │
                          │  /index-repo /chat /repo-status                │
                          │  /repo-gaps  /repo-graph                       │
                          └───────┬────────────────────────────────────────┘
                                  │ calls
                          ┌───────┴────────────────────────────────────────┐
   Core engine            │                   archintel-core                │
                          │                                                 │
                          │  ┌───────────┐  ┌───────────┐  ┌─────────────┐  │
                          │  │ Ingestion │  │ Retrieval │  │  Reasoning  │  │
                          │  │ pipeline  │  │  engine   │  │   (LLM)     │  │
                          │  └─────┬─────┘  └─────┬─────┘  └──────┬──────┘  │
                          │        │              │               │         │
                          │  ┌─────┴─────┐  ┌─────┴─────┐  ┌──────┴──────┐  │
                          │  │ AST       │  │ Call-graph│  │  Negative   │  │
                          │  │ chunkers  │  │ traversal │  │  retrieval  │  │
                          │  │ (py/ts)   │  │           │  │ (gap detect)│  │
                          │  └───────────┘  └───────────┘  └─────────────┘  │
                          │                                                 │
                          │  ┌───────────────── Provider abstraction ────┐  │
                          │  │ LLMProvider: Claude → Gemini → Ollama      │  │
                          │  │ EmbeddingProvider: (OpenAI/Voyage/local)   │  │
                          │  └────────────────────────────────────────────┘ │
                          └───────┬─────────────────────────┬───────────────┘
                                  │                          │
                          ┌───────┴────────┐        ┌────────┴──────────┐
   Storage                │   ChromaDB     │        │  Repo cache +     │
                          │ (vectors +     │        │  graph store      │
                          │  metadata)     │        │  (SQLite/JSON)    │
                          └────────────────┘        └───────────────────┘
```

### Component responsibilities

| Component | Responsibility |
|---|---|
| **Clients (web/ext/cli)** | Thin presentation + interaction. No business logic; they call the FastAPI surface. |
| **FastAPI app** | HTTP boundary, request validation (Pydantic), auth/rate-limit hooks, background-job dispatch for indexing, SSE/streaming for chat. |
| **Ingestion pipeline** | Clone → discover files → parse AST → chunk → enrich metadata → embed → store. Builds the call graph as a side effect. |
| **AST chunkers** | Language-specific: Python (`ast`), JS/TS (`tree-sitter`). Emit canonical `Chunk` objects. |
| **Retrieval engine** | Vector search over ChromaDB + **call-graph expansion** + metadata filtering → ranked context for the LLM. |
| **Call-graph traversal** | Resolves `calls_out`/`called_by` edges; supports N-hop expansion, subgraph extraction, and graph export. |
| **Negative retrieval** | Computes coverage/consistency/staleness gaps over the indexed structure; scores and ranks them. |
| **Reasoning (LLM)** | Prompt assembly + provider call + streaming. Produces grounded answers with citations to chunks. |
| **Provider abstraction** | Uniform `LLMProvider` / `EmbeddingProvider` interfaces with a fallback chain. |
| **ChromaDB** | Persistent vector store; holds embeddings + the chunk metadata used for filtering. |
| **Repo cache + graph store** | Cloned repos, commit metadata, and the resolved call graph (kept relationally for fast traversal). |

## 2.2 Data flow: GitHub URL → answer

The end-to-end path, with the artifact produced at each step:

```
GitHub URL
  │  ① clone (shallow, pinned to a commit SHA)
  ▼
Local repo @ SHA
  │  ② file discovery (respect .gitignore + lang/include/exclude rules)
  ▼
File manifest [(path, language, size, last_modified_commit)]
  │  ③ parse → AST per file (Python ast / tree-sitter for js,ts,tsx,jsx)
  ▼
Per-file syntax trees
  │  ④ chunk: walk AST → emit Chunk per function/class/method/module-block
  ▼
Raw chunks (code + docstring + decorators + imports)
  │  ⑤ enrich: extract calls_out, has_test, last_modified_commit per chunk
  ▼
Enriched chunks
  │  ⑥ resolve call graph across chunks → fill called_by (reverse edges)
  ▼
Chunks with bidirectional call edges  ──────────────┐
  │  ⑦ embed: text = build_embedding_text(chunk)     │ (also persisted to
  ▼                                                   │  the graph store)
Vectors + metadata
  │  ⑧ store: upsert into ChromaDB collection (per repo)
  ▼
Indexed repo (repo_id ready)
  ─────────────────────────────────────────────────────────────────────
QUERY TIME:
User question
  │  ⑨ embed query
  ▼
Query vector
  │  ⑩ vector search (top-k) + metadata filter
  ▼
Seed chunks
  │  ⑪ call-graph expansion (pull callers/callees up to N hops, budgeted)
  ▼
Expanded context set
  │  ⑫ (optional) gap context: attach relevant gaps if the query is about coverage/consistency/staleness
  ▼
Assembled context
  │  ⑬ prompt build → LLMProvider.complete() (Claude→Gemini→Ollama) → stream
  ▼
Grounded answer + chunk citations
```

Steps ①–⑧ are the **ingestion pipeline** (async background job). Steps ⑨–⑬ are the **query path** (per request). Gap detection (§2.3) runs as a post-ingestion pass (after ⑧) and its results are cached for `/repo-gaps` and for ⑫.

## 2.3 Negative retrieval layer (gap detection)

The negative-retrieval layer answers *"what's missing / wrong / stale?"* It runs after indexing and produces a ranked list of `Gap` records (see [Data Models](04-data-models.md#gap)). There are three gap families.

### 2.3.1 Coverage gaps — *"this exists but lacks the thing it should have"*

For each chunk we assert expectations and record violations:

- **Untested code:** a public function/method/class with no incoming reference from a test chunk (`has_test == False`). Severity weighted by fan-in (`len(called_by)`) and whether it's exported/public.
- **Undocumented public API:** an exported/public symbol with an empty/trivial `docstring`.
- **Orphan code:** a chunk with empty `called_by` *and* not an entrypoint/exported/test → possible dead code.
- **Missing error handling:** (heuristic) a function that performs I/O calls (`open`, `requests.*`, `fetch`, db calls) with no surrounding try/except / try-catch.

### 2.3.2 Consistency gaps — *"two sources disagree"*

- **Docstring ↔ signature drift:** documented parameters/returns don't match the actual signature (param names, count, or documented `:returns:` when the function never returns a value).
- **Doc ↔ code drift:** symbols referenced in README/docs that no longer exist in the code (renamed/deleted), or documented config keys absent from the code.
- **Test ↔ code drift:** a test references a symbol/signature that no longer matches the current definition.
- **Naming/contract drift:** an interface/abstract method whose implementations diverge in signature.

### 2.3.3 Staleness gaps — *"this is out of date relative to its neighborhood"*

Computed from `last_modified_commit` + commit timestamps:

- **Stale docs:** a doc/README block last modified at commit older than the code symbols it describes.
- **Stale neighborhood:** a chunk unchanged for a long time while its direct call-graph neighbors churned heavily (candidate for rot or hidden coupling).
- **Stale test:** a test last modified far before the code under test changed.

### 2.3.4 Scoring

Each candidate gap gets a score in `[0, 1]`:

```
score = w_type · type_weight
      + w_impact · impact            # normalized fan-in/centrality of the affected chunk
      + w_recency · recency_factor   # staleness magnitude (commit-age delta), 0 if N/A
      + w_confidence · confidence    # detector certainty (heuristic vs. exact)
```

Weights are configurable per gap family. `impact` uses call-graph centrality (degree, or PageRank in later phases) so gaps on heavily-depended-upon code rank higher. Gaps are stored per repo and exposed via `/repo-gaps/{repo_id}` with filtering by `type`, `severity`, and `path`. They are also injected into chat context (step ⑫) when the question is gap-shaped (detected by an intent classifier or keyword/embedding match against gap topics).

> **Design principle:** detectors are *pluggable*. Each detector implements a common `GapDetector.detect(repo_index) -> list[Gap]` interface so families can be added without touching the engine.

## 2.4 Call-graph traversal design

The call graph is a **directed multigraph**: nodes are chunks (functions/methods/classes); edges are calls. It is built during ingestion and persisted in the graph store; ChromaDB metadata holds a denormalized copy (`calls_out`, `called_by`) for filter-time use.

### Construction (summary; full algorithm in [Pipeline](06-pipeline-design.md#64-call-graph-construction))

1. **Symbol table pass:** build a map of fully-qualified symbol name → chunk_id for every defined function/class/method, per module, honoring imports/aliases.
2. **Call-site extraction:** within each chunk, collect call expressions from the AST (`ast.Call` for Python; `call_expression` / `new_expression` nodes for JS/TS).
3. **Resolution:** resolve each call site to a defined symbol where possible (intra-repo). Unresolved calls (stdlib/third-party) are kept as *external* edges with a flag, not dropped.
4. **Edge insertion:** add `caller_chunk → callee_chunk`; fill `calls_out` on the caller and `called_by` on the callee.

Resolution is necessarily **heuristic** for dynamic languages (best-effort name + scope matching; no full type inference in early phases). Confidence is recorded on each edge so traversal/visualization can distinguish certain vs. probable edges.

### Traversal at query time

Given seed chunks from vector search, the engine expands the context along edges:

- **Direction:** callers (`called_by`), callees (`calls_out`), or both — chosen by query intent ("who calls X" → callers; "what does X do" → callees).
- **Depth:** N hops (default 1–2), **budgeted** by a token cap so expansion never blows the context window.
- **Ranking:** expanded nodes are re-scored by (edge confidence × inverse hop distance × residual vector similarity to the query) and the top ones are kept.

### Traversal as a product surface

- `/repo-graph/{repo_id}` exports the graph (full or a subgraph around a focus symbol) for visualization.
- The same engine produces **module-level** graphs (collapse function nodes to their file/module) for architecture diagrams.

## 2.5 Multi-provider LLM abstraction layer

All model access goes through two interfaces so the rest of the system never imports a vendor SDK directly.

```
LLMProvider (Protocol)
  ├─ name: str
  ├─ complete(messages, *, model, temperature, max_tokens, tools=None) -> Completion
  ├─ stream(messages, ...) -> AsyncIterator[CompletionChunk]
  ├─ count_tokens(text) -> int
  └─ capabilities() -> ProviderCapabilities   # streaming, tools, context_window, vision...

EmbeddingProvider (Protocol)
  ├─ name: str
  ├─ embed(texts: list[str]) -> list[Vector]
  ├─ dimension: int
  └─ max_batch: int
```

Concrete implementations:

| Provider | Role | Notes |
|---|---|---|
| `ClaudeProvider` | **Primary** LLM | Anthropic SDK; default model `claude-opus-4-8` (or a Sonnet tier for cheap/fast paths); supports streaming + tool use. |
| `GeminiProvider` | **Fallback** LLM | Used on Claude error/quota; mapped to an equivalent model tier. |
| `OllamaProvider` | **Local/offline** LLM | For self-hosted / SynapseOS-local deployments; no external calls. |
| Embedding providers | Embeddings | Pluggable (hosted embedding API or a local sentence-transformer); `dimension` is recorded per-collection so a collection is never mixed across embedders. |

**Fallback chain.** A `FallbackLLMProvider` wraps an ordered list `[Claude, Gemini, Ollama]`. On a retryable failure (timeout, 5xx, rate-limit after backoff) it advances to the next provider. The active provider used for an answer is recorded in the response metadata for transparency. Selection is also configurable per request (e.g., force local) and per deployment (e.g., SynapseOS-local pins Ollama).

**Why an abstraction:** (a) resilience and cost control via fallback, (b) offline capability for self-host/SynapseOS, (c) clean seam so SynapseOS can substitute its own provider routing (see [Overview §1.4](01-project-overview.md#14-synapseos-integration-angle)).

## 2.6 ChromaDB collection schema

**One collection per indexed repo**, named `repo_{repo_id}` (stable, derived from `owner/name@embedding_model`). This isolates repos, lets a collection pin a single embedding model + dimension, and makes deletion/reindex trivial.

Each ChromaDB record:

| Field | Source | Purpose |
|---|---|---|
| `id` | `chunk_id` (stable hash of `repo_id + path + symbol_path + content_hash`) | Idempotent upsert; re-index only changes touched chunks. |
| `embedding` | `EmbeddingProvider.embed(build_embedding_text(chunk))` | Vector search. |
| `document` | the chunk's `code` (optionally + docstring) | Returned for citation/display. |
| `metadata` | flattened chunk metadata (below) | Filtering + reconstruction. |

**Metadata stored on each record** (ChromaDB metadata must be flat scalars/strings, so lists are JSON-encoded):

```
repo_id            : str
path               : str            # file path within repo
language           : str            # "python" | "typescript" | "javascript" | ...
type               : str            # "function" | "method" | "class" | "module" | "test" | "doc"
name               : str            # symbol name
symbol_path        : str            # e.g. "pkg.module.Class.method"
docstring          : str            # may be ""
decorators         : str (json)     # ["@app.get", ...]
imports            : str (json)     # imports visible to this chunk
calls_out          : str (json)     # [chunk_id or symbol, ...]
called_by          : str (json)     # [chunk_id, ...]
has_test           : bool
is_exported        : bool
is_entrypoint      : bool
start_line         : int
end_line           : int
last_modified_commit : str          # short SHA
last_modified_ts   : int            # unix ts of that commit
content_hash       : str
embedding_model    : str
chunk_version      : int            # schema version for migrations
```

> ChromaDB only filters on scalar metadata, so list-valued fields (`calls_out`, `called_by`, `imports`, `decorators`) are stored JSON-encoded for *retrieval & display*, while the **authoritative call graph for traversal lives in the graph store** (SQLite). ChromaDB's copy is for cheap filtering ("only test chunks", "only exported functions in path X"), not graph algorithms.

Auxiliary persistence (not in ChromaDB):

- **Graph store (SQLite):** `nodes(chunk_id, …)`, `edges(caller_id, callee_id, kind, confidence, external)`, indexed both directions for O(1) neighbor lookup.
- **Repo registry (SQLite):** `repos(repo_id, url, commit_sha, status, embedding_model, indexed_at, chunk_count, gap_count, …)`.
- **Gap store (SQLite/JSON):** materialized `Gap` records per repo.

See [Data Models](04-data-models.md) for the exact field types and [Pipeline](06-pipeline-design.md) for how each is populated.
