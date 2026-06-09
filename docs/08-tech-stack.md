# 8. Tech Stack

Every dependency, a pinned/target version (as of 2026-06), and **why** it was chosen over alternatives. Versions are targets for the lockfiles; bump within the same major unless noted.

> Pinning policy: pin majors hard, minors loosely (`>=x.y,<x+1`). Tree-sitter grammars and Chroma are pinned tightly because their on-disk/ABI formats matter for reproducibility.

---

## 8.1 Backend / core engine (Python)

| Dependency | Version | Why |
|---|---|---|
| **Python** | `3.12.x` | Modern typing, performance, stable `ast` (`get_source_segment`); broad lib support. |
| **FastAPI** | `>=0.111,<1.0` | Async, Pydantic-native, auto OpenAPI (drives `shared/ts` types), first-class SSE/streaming. |
| **Uvicorn** (`[standard]`) | `>=0.30` | ASGI server for FastAPI; websockets/httptools extras. |
| **Pydantic** | `>=2.7,<3` | Canonical data layer ([Data Models](04-data-models.md)); v2 perf + strict validation; same models serialize to API + Chroma metadata. |
| **pydantic-settings** | `>=2.3` | Env-driven `Settings` (keys, model names, paths). |
| **ChromaDB** | `>=0.5,<0.6` | Required vector DB; embedded mode (no server) for dev/CLI/SynapseOS-local; per-collection isolation; simple metadata filtering. Pinned tight (storage format). |
| **anthropic** | `>=0.30` | `ClaudeProvider` (primary LLM); streaming + tool use; default `claude-opus-4-8`. |
| **google-generativeai** | `>=0.7` | `GeminiProvider` (fallback LLM). |
| **ollama** (python client) | `>=0.3` | `OllamaProvider` — local LLM + local embeddings for offline/SynapseOS. |
| **tree-sitter** | `>=0.22,<0.23` | JS/TS/JSX/TSX AST chunking; battle-tested incremental parser; ABI pinned. |
| **tree-sitter-javascript** | pinned | JS + JSX grammar. |
| **tree-sitter-typescript** | pinned | TS + TSX grammar. |
| *(stdlib)* **ast** | — | Python chunking; no third-party parser needed, exact source segments. |
| **GitPython** *(or `pygit2`)* | `>=3.1` | Clone, ref→SHA resolution, `log`/`blame` for `last_modified_commit`. (`pygit2` is the perf upgrade path.) |
| **sentence-transformers** | `>=3.0` | Local/offline embedding fallback (no hosted key); deterministic, self-hostable. |
| **httpx** | `>=0.27` | Async HTTP for providers/embedders; timeouts + retries. |
| **tenacity** | `>=8.3` | Retry/backoff in the provider fallback chain. |
| **SQLModel** *(or SQLAlchemy core)* | `>=0.0.19` | Graph store / registry / gap store over SQLite; Pydantic-friendly. |
| **alembic** | `>=1.13` | Migrations for the SQLite stores. |
| **aiofiles** | `>=23.2` | Async file IO during discovery/parse. |
| **pathspec** | `>=0.12` | `.gitignore`/glob matching in file discovery. |
| **structlog** | `>=24.1` | Structured logging + per-stage timing. |
| **tiktoken** *(or provider token counters)* | `>=0.7` | Token budgeting for context assembly / embedding truncation. |

### Backend dev/test
| Dependency | Version | Why |
|---|---|---|
| **pytest** + **pytest-asyncio** | `>=8.2` / `>=0.23` | Unit + async integration tests. |
| **ruff** | `>=0.4` | Lint + format (fast, single tool). |
| **mypy** | `>=1.10` | Static typing for `core/`. |
| **httpx**/**pytest** TestClient | — | API tests against fixture repos. |

---

## 8.2 Web (Next.js)

| Dependency | Version | Why |
|---|---|---|
| **Node.js** | `20 LTS` | Stable LTS for Next + extension builds. |
| **Next.js** | `>=14,<15` | App Router, RSC, streaming UI; SSR for repo workspaces. |
| **React** | `18.x` | Required by Next 14. |
| **TypeScript** | `>=5.4` | Types from `shared/ts` (generated from OpenAPI). |
| **Tailwind CSS** | `>=3.4` | Fast, consistent styling. |
| **shadcn/ui** + **Radix UI** | latest | Accessible primitives (dialogs, tables, tabs) for chat/gap UIs. |
| **TanStack Query** | `>=5` | Polling `/repo-status`, caching gaps/graph, request states. |
| **Cytoscape.js** *(or React Flow)* | `>=3.29` | Architecture/call-graph rendering (large-graph layouts; React Flow if node-interaction richness wins). |
| **@microsoft/fetch-event-source** | `>=2.0` | Robust SSE client for streaming `/chat` (auto-reconnect, headers). |
| **shiki** *(or Prism)* | `>=1.6` | Syntax-highlighted code in citation cards. |
| **zod** | `>=3.23` | Runtime validation of API payloads at the client boundary. |

---

## 8.3 Chrome extension

| Dependency | Version | Why |
|---|---|---|
| **Manifest V3** | — | Required for new Chrome extensions; side panel API. |
| **Vite** + **@crxjs/vite-plugin** | `>=5` / latest | Modern MV3 build (HMR, bundling content/background/sidepanel). |
| **React** + **TypeScript** | 18 / 5.4 | Reuse web chat components/patterns. |
| **Tailwind CSS** | `>=3.4` | Consistent styling with web. |
| Shared typed client | — | Same `shared/ts` API client as web; no duplicate contracts. |

---

## 8.4 CLI

| Dependency | Version | Why |
|---|---|---|
| **Python** | `3.12.x` | Embeds `core` directly (validates layering + SynapseOS path). |
| **Typer** | `>=0.12` | Ergonomic CLI (commands, options, help) on top of Click. |
| **Rich** | `>=13.7` | Tables (gaps), trees (graph), progress (index), streamed tokens (chat). |
| **httpx** | `>=0.27` | Server mode (talk to running backend). |
| (reuses backend `core` package) | — | In-process mode (no server) — same engine. |

---

## 8.5 Infra / tooling

| Tool | Version | Why |
|---|---|---|
| **Docker / docker-compose** | latest | Local stack: backend + ChromaDB (+ optional Ollama). |
| **Ollama** (runtime) | latest | Local model host for offline LLM + embeddings. |
| **uv** *(or Poetry)* | latest | Fast Python dependency/venv management across backend + cli workspaces. |
| **pnpm** | `>=9` | Workspace manager for web + extension. |
| **Make** | — | One-liner dev tasks (`make backend`, `make web`, `make index`). |
| **GitHub Actions** | — | CI: lint, type-check, unit + integration tests, type-gen drift check. |

---

## 8.6 Key technology choices, justified

- **ChromaDB over pgvector/Pinecone/Weaviate:** mandated; its embedded (serverless) mode is the decisive feature here — the CLI and the SynapseOS-local module need a vector store with *no* separate service, and per-collection isolation maps cleanly to per-repo indexes. Trade-off: less horizontal scale than a managed DB — acceptable for per-repo workloads; revisit if multi-tenant SaaS scale is needed.
- **stdlib `ast` for Python + tree-sitter for JS/TS:** `ast` gives exact, dependency-free, version-matched parsing for Python; tree-sitter is the standard multi-language incremental parser with maintained JS/TS/JSX/TSX grammars and a query API ideal for chunk extraction. One `Chunker` per language keeps language addition cheap.
- **Provider abstraction (Claude→Gemini→Ollama):** isolates vendor SDKs behind two protocols, enabling the fallback chain (resilience/cost), offline operation (Ollama), and a clean seam for SynapseOS to inject its own routing. No `core` code imports a vendor SDK directly.
- **FastAPI + Pydantic v2 as the spine:** one set of models is the data layer *and* the API contract *and* (flattened) the Chroma metadata, and auto-generates the TypeScript client types — eliminating contract drift between Python and the JS surfaces.
- **SQLite for the graph/registry/gap stores:** the call graph needs cheap bidirectional neighbor lookups and the gaps need filtering/paging — relational, indexed, embedded, zero-ops, and bundles with the CLI/SynapseOS-local module. Chroma holds vectors; SQLite holds structure.
- **Next.js + Cytoscape:** SSR/streaming for the chat UX; Cytoscape for serious graph layouts (the architecture-visualization feature is a first-class differentiator, not an afterthought).

---

## 8.8 As-built deltas (what actually shipped, Phases 0–10)

This doc states the *intended* stack + rationale. The implementation deliberately chose a **leaner dependency set** — fewer libraries, less surface, same behavior. Recorded here so the doc matches reality:

| Intended (above) | As-built | Why the change |
|---|---|---|
| `anthropic` / `google-generativeai` / `ollama` SDKs | **`httpx` only** — one call shape per provider (`claude.py`/`groq.py`/`gemini.py`/`ollama.py`) | Four SDKs = four dependency trees + auth quirks; one `httpx` surface keeps `core` light and the providers symmetric. **Groq** (OpenAI-compatible) was added as a fast, free dev/test provider. |
| `GitPython` / `pygit2` | **stdlib `subprocess` + `git`** (`cloner.py`, `diff/source.py`) | Clone + `rev-parse` + `diff`/`show` are a handful of CLI calls; no library needed. |
| `SQLModel` / SQLAlchemy | **stdlib `sqlite3`** (raw SQL, WAL) | Stores are small + relational; raw SQL is zero-dep and transparent. **Alembic** still manages the `registry`; derived stores self-heal (`CREATE TABLE IF NOT EXISTS`). |
| `tiktoken` | **char/4 token approximation** | Avoids a heavy dep; good enough for budgeting + cost estimates. |
| `tenacity` | **plain try/except advance** in `FallbackLLMProvider` | The chain only needs "advance on error before first token"; a retry lib was overkill. |
| `aiofiles` | sync file IO in discovery | Indexing is a background job; sync IO is simpler and fine. |
| **PyYAML** *(not previously listed)* | **added** | Loads `config/pricing.yaml` for cost tracking (with a built-in fallback if absent). |
| web: `shadcn/ui` + Radix + `zod` + `@microsoft/fetch-event-source` | **plain Tailwind + a custom `fetch`-reader SSE client** | Fewer deps, reliable headless build; **shiki** + **Cytoscape** + **TanStack Query** are used as intended. |
| extension: "reuse web components" | **duplicated minimal chat in the extension** | Separate Vite build root; a shared UI package is a future consolidation. |
| `pnpm` workspaces | **npm** (web + extension) | Simpler on the dev machine; lockfiles are per-package. |
| CLI packaging | **hatchling** (`cli/pyproject.toml`, `project.scripts archintel`) | Standard, minimal build backend. |

Net effect: the engine's third-party footprint is essentially `fastapi`, `pydantic`, `chromadb`, `httpx`, `structlog`, `pyyaml`, `tree-sitter*`, and (optional) `sentence-transformers` — everything else is stdlib. That's what makes the in-process CLI / SynapseOS embedding genuinely lightweight.

---

## 8.7 Version pinning summary

- **Hard-pinned (reproducibility-critical):** ChromaDB minor, tree-sitter + grammars (ABI/storage formats).
- **Major-pinned, minor-flexible:** FastAPI, Pydantic, Next.js, React, provider SDKs.
- **Floating (dev tooling):** ruff, mypy, pytest, Docker, uv/pnpm.
- All exact resolved versions live in the lockfiles (`uv.lock` / `pnpm-lock.yaml`), regenerated per phase; this doc states the *intended* targets and rationale.
