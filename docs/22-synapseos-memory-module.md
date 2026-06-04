# 22. SynapseOS Memory Module Interface

> The precise contract for the **Phase 8** `MemoryModule` adapter introduced in [Project Overview §1.4](01-project-overview.md#14-synapseos-integration-angle) and [Phase Plan Phase 8](07-phase-plan.md#phase-8). Builds on the provider abstraction ([Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) and the layering rule ([Folder Structure](03-folder-structure.md)). Local-first posture per [Tech Stack §8.1](08-tech-stack.md).

---

## 22.1 What this document is

This is the **interface contract** by which SynapseOS consumes ArchIntel as a codebase memory module. It specifies the Python protocol, the structured recall payload, the `check_before_write` capability, cross-session episodic memory, provider-routing handoff, local-first defaults, and the adapter's implementation shape.

### 22.1.1 Why an adapter, not "just call the REST API"
SynapseOS *could* call the FastAPI endpoints ([API §5](05-api-design.md)). The `MemoryModule` adapter exists because the in-process module path is **structurally better** for an embedded host:

| Aspect | FastAPI surface | `MemoryModule` adapter |
|---|---|---|
| Transport | HTTP/JSON + SSE | in-process Python calls (no network) |
| Payloads | JSON envelopes (prose-oriented `/chat`) | **structured Python objects** (chunks + graph + gaps) |
| Providers | ArchIntel's own chain | **host-injected** (SynapseOS's routing, §22.5) |
| Offline | depends on deployment | **guaranteed** in `SYNAPSEOS_MODE` (§22.6) |
| Coupling | network contract | thin import of `core.engine` (no `api/`, [§22.7](#227-adapter-implementation-sketch)) |

The adapter is the clean seam the layering rule was designed for ([Folder Structure](03-folder-structure.md)): `core` depends on nothing client-specific, so wrapping `core.engine` for SynapseOS is a thin translation, not a re-implementation.

---

## 22.2 Memory provider contract

The full protocol SynapseOS programs against:

```python
class CodebaseMemoryProvider(Protocol):
    def index(self, repo_url: str, ref: str | None = None,
              force: bool = False) -> str: ...                       # returns repo_id
    def recall(self, repo_id: str, query: str,
               top_k: int = 12, expand_hops: int = 1) -> "StructuredRecall": ...
    def recall_gaps(self, repo_id: str, query: str | None = None,
                    family: "GapFamily | None" = None) -> list["Gap"]: ...
    def recall_graph(self, repo_id: str, focus: str | None = None,
                     depth: int = 2) -> "GraphSlice": ...
    def status(self, repo_id: str) -> "RepoStatus": ...
    def forget(self, repo_id: str) -> None: ...
    def list_indexed(self) -> list["RepoRecord"]: ...
    # extended capabilities (this doc):
    def check_before_write(self, repo_id: str,
                           description: str) -> "ConsistencyReport": ...   # §22.3
```

Each method maps directly onto `core.engine` capabilities (and the corresponding REST endpoint), returning the **same Pydantic models** defined in [Data Models](04-data-models.md) — `Gap` ([§4.3](04-data-models.md#43-gap)), `GraphSlice` ([§4.4](04-data-models.md#44-graph-models)), `RepoStatus`/`RepoRecord` ([§4.5](04-data-models.md#45-repo--index-models)), `Chunk` ([§4.2](04-data-models.md#42-chunk)), `Citation` ([§4.6](04-data-models.md#46-chat-models)). No new serialization layer — the host gets typed objects.

| Method | Wraps | REST analogue |
|---|---|---|
| `index` | `engine.index()` ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) | `POST /index-repo` |
| `recall` | retrieve + graph-expand + gap-inject ([doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)) | `POST /chat` (but structured, not prose) |
| `recall_gaps` | gap store query | `GET /repo-gaps` |
| `recall_graph` | graph traversal ([§2.4](02-architecture.md#24-call-graph-traversal-design)) | `GET /repo-graph` |
| `status` | registry lookup | `GET /repo-status` |
| `forget` | full purge ([doc 14 §14.4.3](14-security.md#144-private-repo-exposure)) | `DELETE /repos/{id}` |
| `list_indexed` | registry list | `GET /repos` |
| `check_before_write` | new (§22.3) | none (module-only) |

### 22.2.1 `StructuredRecall`
The key difference from `/chat`: `recall()` returns **structure, not prose**. A host agent gets graph-shaped memory it can reason over, not a paragraph it must re-parse:

```python
class StructuredRecall(BaseModel):
    repo_id: str
    query: str
    query_intent: str                  # factual | relational | gap_shaped (doc 09 §9.1)
    chunks: list[Chunk]                # retrieved + graph-expanded context (Data Models §4.2)
    graph_slice: GraphSlice            # the call-graph neighborhood of the results (§4.4)
    gaps: list[Gap]                    # relevant gaps (if query is gap-shaped / adjacency-gated, doc 09 §9.1.4)
    citations: list[Citation]          # provenance: file:line for every chunk, with `via` (§4.6)
    episodes: list["Episode"] = []     # relevant past Q&A for this repo (§22.4), if enabled
```

`recall()` runs the same retrieval pipeline as chat ([doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)) up to — but **not including** — the LLM answer-generation step. It returns the *assembled context* (chunks + graph + gaps + citations) so the **host's** agent/LLM does the reasoning. This is what makes ArchIntel a memory module rather than a chatbot: it supplies grounded, structured recall; SynapseOS decides what to do with it.

---

## 22.3 Check before write

The highest-value SynapseOS use case: **before an agent generates new code, it checks ArchIntel for consistency with the existing codebase** — so generated code matches existing conventions, reuses what exists, and doesn't conflict.

```python
def check_before_write(repo_id: str, description: str) -> ConsistencyReport: ...

class ConsistencyReport(BaseModel):
    similar_existing: list[Chunk]          # code that already does something similar (reuse candidates)
    naming_conventions: dict[str, str]     # observed patterns: {"functions":"snake_case",
                                           #   "test_files":"test_*.py", "async_prefix":"a*", ...}
    calling_conventions: dict[str, str]    # {"error_handling":"raises AppError",
                                           #   "logging":"structlog.get_logger(__name__)",
                                           #   "db_access":"via repository layer"}
    potential_conflicts: list[str]         # e.g. "a function named `parse_url` already exists in app.util"
    suggested_symbol_path: str             # where this should live: "app.payments.refund.process_refund"
    confidence: float
```

### 22.3.1 Implementation
```
check_before_write(repo_id, description):
    1. embed(description) → vector                                   # what the agent wants to build
    2. similar = vector_search(repo_id, vector, top_k)               # existing similar code (§6.3)
    3. naming_conventions  = infer from symbol names across the repo  # casing, prefixes, test patterns
    4. calling_conventions = infer from the call graph + imports of   # how peers handle errors/logging/IO
                             the modules nearest `similar`            #   (sampled from neighbors, §6.4)
    5. potential_conflicts = name collisions: does a symbol with the  # symbol table lookup (§6.4 Phase A)
                             intended name already exist?
    6. suggested_symbol_path = nearest existing module/package to the # place it beside its peers
                             similar code + the intended name
    7. return ConsistencyReport(...)
```

This reuses existing machinery: vector search ([§6.3](06-pipeline-design.md#63-embedding-strategy)) for similarity, the symbol table ([§6.4 Phase A](06-pipeline-design.md#64-call-graph-construction)) for conflict detection, the call graph ([§6.4](06-pipeline-design.md#64-call-graph-construction)) for convention inference. It is essentially `recall()` re-purposed for a *prospective* description rather than a question — turning ArchIntel's read-only understanding into a **pre-write guardrail** for the host's code-generating agents. (ArchIntel still never writes code itself — [Overview §1.5](01-project-overview.md#15-non-goals-for-now); it advises the host, which writes.)

---

## 22.4 Cross-session memory of questions asked

ArchIntel gains **episodic memory** per repo per SynapseOS session — so an agent benefits from what was asked before.

```sql
episode_memory(
  id PK, repo_id, session_id,
  question, answer,
  citation_ids JSON,         -- chunk_ids cited (Data Models §4.6)
  embedding BLOB,            -- vector of the question (for relevance retrieval)
  created_at,
  INDEX(repo_id), INDEX(session_id)
)
```

```python
class Episode(BaseModel):
    question: str
    answer: str
    citation_ids: list[str]
    created_at: int
    relevance: float          # cosine(current query, this episode's question)
```

- **Write:** after the host generates an answer from a `recall()`, it (optionally) calls `remember(repo_id, session_id, question, answer, citation_ids)` to store the episode.
- **Read:** `recall()` optionally retrieves the top relevant past episodes (by embedding similarity of the new query to stored questions) and returns them in `StructuredRecall.episodes`. A new session about the same repo thus starts with relevant prior Q&A as additional context — *"you previously established that auth uses `verify_token`; here's the new question's context plus that prior finding."*
- **Scope & isolation:** episodes are scoped by `repo_id` (+ `session_id` for within-session continuity) and owner-isolated ([doc 14 §14.3](14-security.md#143-multi-user-data-isolation)). Disabled by a flag (`EPISODIC_MEMORY_ENABLED`) for hosts that manage their own conversation memory.

This makes the module **stateful across sessions** in a controlled, retrievable way — episodic memory layered on top of the structural (chunk/graph/gap) memory.

---

## 22.5 Provider routing handoff

ArchIntel has its own fallback chain (Claude→Gemini→Ollama, [Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)). SynapseOS has its *own* provider routing. The adapter lets the host **inject its providers**, so the module inherits the host's model policy and keys rather than running a competing chain:

```python
class MemoryModule:
    def __init__(self,
                 llm_provider: LLMProvider | None = None,        # if None → ArchIntel's chain
                 embedding_provider: EmbeddingProvider | None = None,
                 settings: Settings | None = None): ...
```

- **Dependency injection.** SynapseOS passes its own `LLMProvider`/`EmbeddingProvider` (conforming to the protocols in [§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) into the adapter constructor. ArchIntel uses them for any LLM/embedding work (`check_before_write` inference, episodic embedding, optional answer generation). If not supplied, ArchIntel falls back to its own configured chain.
- **Embedding consistency.** The injected `EmbeddingProvider` must match the embedder a repo was indexed with — the per-collection `embedding_model` pin ([§2.6](02-architecture.md#26-chromadb-collection-schema), [doc 12 §12.6](12-reindex-strategy.md#126-re-index-triggers)) is enforced; a mismatch triggers a full re-index under the host's embedder (the host is told this is happening, since it's costly, [doc 20](20-cost-tracking.md)).
- **`SYNAPSEOS_MODE=true`** (config) pins local providers and **disables all external API calls** (§22.6) — the host's offline guarantee flows through.

Because both ArchIntel and SynapseOS speak the same two provider protocols, the handoff is a constructor argument, not an integration project.

---

## 22.6 Local-first defaults for SynapseOS

When `SYNAPSEOS_MODE=true`, the module runs **fully offline** — the strictest network posture, matching a self-hosted SynapseOS:

| Component | SynapseOS-mode default |
|---|---|
| **LLM** | Ollama local model ([§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) — a code-capable model (e.g. a code-tuned local model) configured via `OLLAMA_CODE_MODEL` |
| **Embeddings** | local sentence-transformer ([§6.3](06-pipeline-design.md#63-embedding-strategy), [Tech Stack §8.1](08-tech-stack.md)) — no hosted embedder |
| **Vector store** | ChromaDB embedded mode ([§2.6](02-architecture.md#26-chromadb-collection-schema)) — no separate service |
| **Stores** | SQLite (graph/registry/gaps/episodes) — embedded |
| **Network** | **zero external calls** — enforced and asserted ([Phase 7 exit criteria](07-phase-plan.md#phase-7), [doc 14 §14.7](14-security.md#147-deployment-modes--their-security-profiles)) |

- **No external dependency:** index + recall + check_before_write all run on local compute. This is the deployment the SynapseOS integration targets — a personal OS that owns its data and runs without sending code to third-party APIs.
- **Ollama model choice:** the configured model should be code-understanding-capable; the doc recommends a code-tuned model for `recall`/`check_before_write` quality, with quality measured by the [eval framework (doc 11)](11-eval-framework.md) run against the local provider.
- **Cost:** all operations are `local: true` ([doc 20 §20.2](20-cost-tracking.md#202-cost-model-per-provider)) — $0 metered, only local compute.

---

## 22.7 Adapter implementation sketch

```
backend/archintel/core/synapseos/adapter.py     # lives INSIDE core (Folder Structure §03)
```

```python
# adapter.py — THIN wrapper over core.engine; NO business logic, NO framework imports
from archintel.core.engine import ArchIntelEngine
from archintel.core.providers.base import LLMProvider, EmbeddingProvider

class MemoryModule(CodebaseMemoryProvider):
    def __init__(self, llm_provider=None, embedding_provider=None, settings=None):
        self._engine = ArchIntelEngine(            # the same engine the CLI & API use
            llm=llm_provider, embedder=embedding_provider, settings=settings)

    def index(self, repo_url, ref=None, force=False) -> str:
        return self._engine.index(repo_url, ref=ref, force_reindex=force)

    def recall(self, repo_id, query, top_k=12, expand_hops=1) -> StructuredRecall:
        ctx = self._engine.assemble_context(          # retrieve+expand+gap-inject, NO LLM answer
            repo_id, query, top_k=top_k, expand_hops=expand_hops)
        eps = self._engine.recall_episodes(repo_id, query) if EPISODIC_MEMORY_ENABLED else []
        return StructuredRecall(repo_id=repo_id, query=query,
                                query_intent=ctx.intent, chunks=ctx.chunks,
                                graph_slice=ctx.graph_slice, gaps=ctx.gaps,
                                citations=ctx.citations, episodes=eps)

    def check_before_write(self, repo_id, description) -> ConsistencyReport:
        return self._engine.check_before_write(repo_id, description)   # §22.3
    # ... status / forget / list_indexed / recall_gaps / recall_graph — all one-line delegations
```

### 22.7.1 Layering & import rules
- The adapter imports **only** `core.engine` and `core.providers.base` — **never** `api/`, `jobs/`, `web/`, or any web framework. This is the layering rule ([Folder Structure](03-folder-structure.md)) and is verified in CI (cross-cutting checklist, [doc 10](10-phase-tracker.md)). It's why the adapter is ~one delegation per method, not a re-implementation.
- All business logic lives in `core.engine`; the adapter only translates shapes (engine results → `StructuredRecall`/`ConsistencyReport`). A bug fixed in the engine fixes it for the API, the CLI, and SynapseOS simultaneously.

### 22.7.2 How SynapseOS imports & instantiates it
```python
from archintel.core.synapseos.adapter import MemoryModule
mem = MemoryModule(llm_provider=synapse_llm, embedding_provider=synapse_embedder,
                   settings=Settings(SYNAPSEOS_MODE=True))
repo_id = mem.index("https://github.com/myorg/service")
recall  = mem.recall(repo_id, "how is auth enforced on the admin routes?")
report  = mem.check_before_write(repo_id, "add an endpoint to refund a payment")
```

### 22.7.3 Thread-safety / async considerations
- `ArchIntelEngine` methods are designed to be **safe to call from multiple host tasks**: the ChromaDB client and SQLite stores use connection-per-operation or a pooled connection guarded for concurrency; indexing runs through the same job queue ([jobs/queue.py](03-folder-structure.md)) with per-`repo_id` locking ([doc 12 §12.6.1](12-reindex-strategy.md#126-re-index-triggers)).
- The adapter exposes **sync methods** (simplest for a host to call); long operations (`index`) return quickly with a `repo_id` and the host polls `status()` — mirroring the async `POST /index-repo` contract ([API §5.2](05-api-design.md#52-post-index-repo)). An async wrapper (`AsyncMemoryModule`) is provided for hosts that prefer awaitable calls, delegating to the same engine.

---

## 22.8 Phase 8 exit criteria (extends the phase plan)

Augments the [Phase 8 exit criteria](07-phase-plan.md#phase-8) and the [phase tracker (doc 10)](10-phase-tracker.md) Phase 8 section:

- [ ] `MemoryModule` implements the full `CodebaseMemoryProvider` protocol; every method delegates to `core.engine` (no business logic in the adapter).
- [ ] `recall()` returns a typed `StructuredRecall` (chunks + graph slice + gaps + citations), **not** a prose string.
- [ ] **`check_before_write()` works** and returns meaningful `ConsistencyReport`s (similar code, conventions, conflicts, suggested location) on fixture repos.
- [ ] **Cross-session episodic memory** stores and retrieves relevant past Q&A pairs for a repo across sessions.
- [ ] A **host-supplied provider** fully overrides ArchIntel's default chain (verified by injecting a mock provider and asserting ArchIntel's chain is unused).
- [ ] **`SYNAPSEOS_MODE=true` runs fully offline** — index + recall + check_before_write with **zero external network calls** (asserted under a network sandbox, [doc 14 §14.7](14-security.md#147-deployment-modes--their-security-profiles)).
- [ ] The adapter imports nothing from `api/`/`web/`/frameworks (CI layering check passes).
- [ ] The adapter passes the **same integration tests** as the FastAPI surface (same engine, same expected results).
