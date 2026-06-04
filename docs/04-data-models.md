# 4. Data Models

This is the canonical data layer. All models are **Pydantic v2** (`backend/archintel/core/models/`). Field names here are authoritative and are mirrored into `shared/schema/*.json` and `shared/ts/models.ts` for the TypeScript clients.

> Notation: `str | None = None` means optional; `list[X] = []` means defaults to empty. Enums are `str`-valued so they serialize cleanly to JSON and to ChromaDB metadata.

---

## 4.1 Enums

```python
class Language(str, Enum):
    PYTHON     = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    TSX        = "tsx"
    JSX        = "jsx"
    MARKDOWN   = "markdown"
    OTHER      = "other"

class ChunkType(str, Enum):
    MODULE   = "module"     # module-level code / top-level statements
    CLASS    = "class"
    FUNCTION = "function"   # free function
    METHOD   = "method"     # function defined inside a class
    TEST     = "test"       # function/file detected as a test
    DOC       = "doc"       # README / markdown / docstring block

class GapType(str, Enum):
    # coverage
    UNTESTED          = "untested"
    UNDOCUMENTED      = "undocumented"
    ORPHAN            = "orphan"
    NO_ERROR_HANDLING = "no_error_handling"
    # consistency
    DOCSTRING_DRIFT   = "docstring_drift"      # docstring ↔ signature
    DOC_CODE_DRIFT    = "doc_code_drift"       # README/docs ↔ code
    TEST_CODE_DRIFT   = "test_code_drift"
    CONTRACT_DRIFT    = "contract_drift"       # interface/impl divergence
    # staleness
    STALE_DOC         = "stale_doc"
    STALE_NEIGHBORHOOD= "stale_neighborhood"
    STALE_TEST        = "stale_test"

class GapFamily(str, Enum):
    COVERAGE    = "coverage"
    CONSISTENCY = "consistency"
    STALENESS   = "staleness"

class Severity(str, Enum):
    INFO   = "info"
    LOW    = "low"
    MEDIUM = "medium"
    HIGH   = "high"
    CRITICAL = "critical"

class RepoState(str, Enum):
    QUEUED    = "queued"
    CLONING   = "cloning"
    PARSING   = "parsing"
    CHUNKING  = "chunking"
    GRAPHING  = "graphing"
    EMBEDDING = "embedding"
    DETECTING_GAPS = "detecting_gaps"
    READY     = "ready"
    FAILED    = "failed"

class EdgeKind(str, Enum):
    CALL       = "call"
    INSTANTIATE= "instantiate"   # new X() / X()
    INHERIT    = "inherit"       # class subclassing
    IMPORT     = "import"        # module-level dependency edge
```

---

## 4.2 Chunk

The unit of indexing. This is the schema the prompt requires, plus the fields the engine needs.

```python
class Chunk(BaseModel):
    # identity
    chunk_id: str                      # stable hash(repo_id+path+symbol_path+content_hash)
    repo_id: str

    # the requested core fields
    type: ChunkType
    name: str                          # symbol name (e.g. "create_user")
    file: str                          # path within the repo (alias-exported as "path")
    language: Language
    code: str                          # the exact source text of the chunk
    docstring: str | None = None       # leading docstring / jsdoc, if any
    imports: list[str] = []            # import statements visible to this chunk
    decorators: list[str] = []         # ["@app.post('/x')", "@staticmethod", ...]
    calls_out: list[str] = []          # chunk_ids this chunk calls (intra-repo)
    called_by: list[str] = []          # chunk_ids that call this chunk
    has_test: bool = False             # is this symbol exercised by a test chunk?
    last_modified_commit: str | None = None   # short SHA from git

    # supporting structural fields
    symbol_path: str                   # "pkg.module.Class.method"
    signature: str | None = None       # rendered signature for drift checks
    parent_symbol: str | None = None   # enclosing class/module symbol_path
    start_line: int
    end_line: int
    is_exported: bool = False          # public/exported symbol?
    is_entrypoint: bool = False        # main / route handler / CLI command / __main__
    external_calls: list[str] = []     # unresolved (stdlib/3rd-party) call targets
    content_hash: str                  # hash of `code` for idempotent upsert
    last_modified_ts: int | None = None# unix ts of last_modified_commit
    embedding_model: str | None = None # which embedder produced its vector
    chunk_version: int = 1             # schema/migration version

    # transient (not persisted to Chroma document; used during build)
    raw_call_sites: list[str] = []     # pre-resolution call expressions
```

### Field reference

| Field | Type | Meaning / how it's filled |
|---|---|---|
| `type` | `ChunkType` | From AST node kind; `TEST`/`DOC` overridden by detection rules. |
| `name` | `str` | Identifier of the function/class/method; for `MODULE` it's the module name. |
| `file` | `str` | Repo-relative path. Serialized also as `path` for client friendliness. |
| `language` | `Language` | From file extension + parser used. |
| `code` | `str` | Exact source slice `[start_line, end_line]`. Stored as the Chroma `document`. |
| `docstring` | `str?` | Python docstring / JSDoc / leading comment block. `None` ⇒ undocumented candidate. |
| `imports` | `list[str]` | Module-level imports in scope (used by the resolver and shown to the LLM). |
| `decorators` | `list[str]` | Used to detect routes, tests (`@pytest`), entrypoints, staticmethods, etc. |
| `calls_out` | `list[str]` | **Resolved** intra-repo callees (chunk_ids). Filled in the graph pass. |
| `called_by` | `list[str]` | Reverse edges; filled after all `calls_out` are known. Drives `has_test`, orphan detection, centrality. |
| `has_test` | `bool` | `True` if any `called_by` chunk has `type == TEST` (or a name-convention match). |
| `last_modified_commit` | `str?` | Short SHA of the last commit touching these lines (git log/blame). |
| `signature` | `str?` | Normalized parameter list + return annotation; basis for docstring/test drift. |
| `is_exported` | `bool` | Python: not `_`-prefixed / in `__all__`; JS/TS: `export`. |
| `is_entrypoint` | `bool` | `__main__`, FastAPI/Flask route, CLI command, JS entry, etc. |
| `external_calls` | `list[str]` | Unresolved targets kept for "uses requests/fetch/db" heuristics (error-handling gap). |

---

## 4.3 Gap

```python
class GapEvidence(BaseModel):
    chunk_id: str
    file: str
    start_line: int
    end_line: int
    snippet: str | None = None         # short excerpt illustrating the gap
    related_chunk_id: str | None = None# e.g. the doc that drifted from the code

class Gap(BaseModel):
    gap_id: str                        # stable hash(repo_id+type+chunk_id+detector_version)
    repo_id: str
    type: GapType
    family: GapFamily
    severity: Severity
    score: float                       # 0..1 ranked score (see Architecture §2.3.4)

    title: str                         # human summary: "Public function `parse_url` has no test"
    detail: str                        # longer explanation of why it's flagged
    suggestion: str | None = None      # actionable next step

    primary_chunk_id: str              # the chunk the gap is about
    evidence: list[GapEvidence] = []   # supporting locations

    # score components (for transparency / tuning)
    type_weight: float
    impact: float                      # normalized call-graph centrality of the chunk
    recency_factor: float = 0.0        # staleness magnitude; 0 if N/A
    confidence: float                  # detector certainty
    detector: str                      # which detector produced it
    detector_version: int = 1
    detected_at: int                   # unix ts
```

---

## 4.4 Graph models

```python
class GraphNode(BaseModel):
    chunk_id: str
    name: str
    symbol_path: str
    file: str
    type: ChunkType
    language: Language
    is_exported: bool = False
    is_entrypoint: bool = False
    has_test: bool = False
    in_degree: int = 0
    out_degree: int = 0
    centrality: float | None = None    # degree or PageRank (later phase)
    module: str | None = None          # for module-level collapsing

class GraphEdge(BaseModel):
    source: str                        # caller chunk_id (or module id)
    target: str                        # callee chunk_id (or module id)
    kind: EdgeKind = EdgeKind.CALL
    confidence: float = 1.0            # resolution certainty (heuristic vs exact)
    external: bool = False             # target is stdlib/3rd-party (unresolved intra-repo)
    weight: int = 1                    # call-site count (for collapsed/module edges)

class GraphSlice(BaseModel):
    repo_id: str
    level: Literal["symbol", "module"] = "symbol"
    focus: str | None = None           # symbol_path the slice is centered on
    depth: int | None = None           # hops included around focus
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False            # did we cap node/edge count?
    stats: dict[str, int] = {}         # node_count, edge_count, external_edge_count, ...
```

---

## 4.5 Repo / index models

```python
class IndexRequest(BaseModel):
    repo_url: HttpUrl                  # https://github.com/owner/name
    ref: str | None = None             # branch/tag/SHA; default = repo default branch
    include_globs: list[str] = []      # override default file selection
    exclude_globs: list[str] = []
    embedding_model: str | None = None # default from config
    force_reindex: bool = False

class IndexResponse(BaseModel):
    repo_id: str
    state: RepoState
    job_id: str
    poll_url: str                      # /repo-status/{repo_id}

class RepoRecord(BaseModel):
    repo_id: str                       # hash(owner/name@embedding_model)
    repo_url: HttpUrl
    owner: str
    name: str
    ref: str
    commit_sha: str
    state: RepoState
    embedding_model: str
    chunk_count: int = 0
    edge_count: int = 0
    gap_count: int = 0
    languages: dict[str, int] = {}     # language -> chunk count
    indexed_at: int | None = None
    error: str | None = None

class RepoStatus(BaseModel):
    repo_id: str
    state: RepoState
    progress: float                    # 0..1
    step_detail: str | None = None     # "embedding 1200/3400 chunks"
    chunk_count: int = 0
    edge_count: int = 0
    gap_count: int = 0
    error: str | None = None
```

---

## 4.6 Chat models

```python
class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str

class ChatRequest(BaseModel):
    repo_id: str
    message: str
    history: list[ChatMessage] = []
    provider: str | None = None        # force "claude"|"gemini"|"ollama"
    top_k: int = 12                    # vector seeds
    expand_hops: int = 1               # call-graph expansion depth
    include_gaps: bool = True          # allow gap context injection
    stream: bool = True

class Citation(BaseModel):
    chunk_id: str
    file: str
    start_line: int
    end_line: int
    symbol_path: str
    score: float                       # retrieval relevance
    via: Literal["vector", "graph", "gap"]  # how it entered the context

class ChatResponse(BaseModel):         # non-streaming form
    repo_id: str
    answer: str
    citations: list[Citation] = []
    gaps_referenced: list[str] = []    # gap_ids surfaced in the answer
    provider_used: str                 # which provider actually answered
    model_used: str
    usage: dict[str, int] = {}         # prompt/completion tokens
    latency_ms: int

# Streaming (SSE) event payloads:
class ChatStreamEvent(BaseModel):
    event: Literal["token", "citations", "done", "error"]
    data: str | list[Citation] | ChatResponse | dict
```

---

## 4.7 Provider models

```python
class ProviderCapabilities(BaseModel):
    streaming: bool
    tools: bool
    vision: bool = False
    context_window: int
    max_output_tokens: int

class Completion(BaseModel):
    text: str
    model: str
    provider: str
    usage: dict[str, int] = {}
    stop_reason: str | None = None

class CompletionChunk(BaseModel):
    delta: str
    done: bool = False
    usage: dict[str, int] | None = None

class EmbeddingResult(BaseModel):
    vectors: list[list[float]]
    model: str
    dimension: int
```

---

## 4.8 ChromaDB metadata (what is stored vs. what is reconstructed)

ChromaDB metadata must be **flat scalars** (`str`, `int`, `float`, `bool`). The mapping from `Chunk` → Chroma record:

| Chroma field | Value | Notes |
|---|---|---|
| `id` | `chunk.chunk_id` | idempotent upsert key |
| `document` | `chunk.code` | (+ docstring prepended, configurable) |
| `embedding` | vector of `build_embedding_text(chunk)` | see [Pipeline §6.3](06-pipeline-design.md#63-embedding-strategy) |
| metadata → `repo_id` | `str` | filter scope |
| metadata → `path` | `chunk.file` | |
| metadata → `language` | `chunk.language.value` | filterable |
| metadata → `type` | `chunk.type.value` | filterable (e.g. only `test`) |
| metadata → `name` | `chunk.name` | |
| metadata → `symbol_path` | `chunk.symbol_path` | |
| metadata → `docstring` | `chunk.docstring or ""` | |
| metadata → `decorators` | `json.dumps(chunk.decorators)` | list → JSON string |
| metadata → `imports` | `json.dumps(chunk.imports)` | list → JSON string |
| metadata → `calls_out` | `json.dumps(chunk.calls_out)` | list → JSON string |
| metadata → `called_by` | `json.dumps(chunk.called_by)` | list → JSON string |
| metadata → `has_test` | `bool` | filterable |
| metadata → `is_exported` | `bool` | filterable |
| metadata → `is_entrypoint` | `bool` | filterable |
| metadata → `start_line` / `end_line` | `int` | |
| metadata → `last_modified_commit` | `str` | |
| metadata → `last_modified_ts` | `int` | filterable (staleness) |
| metadata → `content_hash` | `str` | |
| metadata → `embedding_model` | `str` | guards against mixing embedders |
| metadata → `chunk_version` | `int` | migration |

> **Authoritative graph lives in SQLite, not Chroma.** The JSON-encoded `calls_out`/`called_by` in Chroma metadata are a convenience copy for display/filtering; all traversal/centrality runs against the graph store (`edges` table) for correctness and speed. See [Architecture §2.6](02-architecture.md#26-chromadb-collection-schema).

### SQLite tables (graph + registry + gaps)

```
repos(repo_id PK, repo_url, owner, name, ref, commit_sha, state, embedding_model,
      chunk_count, edge_count, gap_count, languages_json, indexed_at, error)

nodes(chunk_id PK, repo_id, name, symbol_path, file, type, language,
      is_exported, is_entrypoint, has_test, start_line, end_line,
      in_degree, out_degree, centrality, last_modified_commit, last_modified_ts)

edges(id PK, repo_id, source_id, target_id, kind, confidence, external, weight,
      INDEX(repo_id, source_id), INDEX(repo_id, target_id))   -- bidirectional lookup

gaps(gap_id PK, repo_id, type, family, severity, score, title, detail, suggestion,
     primary_chunk_id, evidence_json, type_weight, impact, recency_factor,
     confidence, detector, detector_version, detected_at,
     INDEX(repo_id, family), INDEX(repo_id, severity))
```
