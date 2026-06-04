# 3. Folder Structure

Monorepo. Python backend + core engine, Next.js web app, Chrome (MV3) extension, Python CLI, and a shared schema package. The **core engine** (`backend/archintel/core`) is the reusable heart that the FastAPI app, the CLI, and (Phase 8) the SynapseOS module all import.

```
ArchIntel/
├── README.md                       # Project entry; links to all docs
├── LICENSE
├── .gitignore
├── .env.example                    # All config keys with placeholder values
├── docker-compose.yml              # Backend + ChromaDB + (optional) Ollama for local dev
├── Makefile                        # dev shortcuts: make backend / web / index / test
├── pyproject.toml                  # Workspace-level Python config (ruff, black, mypy, pytest)
│
├── docs/                           # ← you are here (documentation suite)
│   ├── 01-project-overview.md
│   ├── 02-architecture.md
│   ├── 03-folder-structure.md
│   ├── 04-data-models.md
│   ├── 05-api-design.md
│   ├── 06-pipeline-design.md
│   ├── 07-phase-plan.md
│   └── 08-tech-stack.md
│
├── shared/                         # Cross-language contracts shared by all surfaces
│   ├── schema/
│   │   ├── openapi.json             # Generated from FastAPI; source of truth for clients
│   │   ├── chunk.schema.json        # JSON Schema for the canonical Chunk (for TS/ext/cli)
│   │   └── gap.schema.json          # JSON Schema for Gap records
│   ├── ts/                          # Generated TypeScript types (consumed by web + extension)
│   │   ├── api.ts                   # Types generated from openapi.json
│   │   └── models.ts                # Chunk / Gap / GraphNode TS interfaces
│   └── README.md                    # How types are generated & kept in sync
│
├── backend/                        # FastAPI app + the core engine
│   ├── pyproject.toml               # Backend deps (fastapi, chromadb, anthropic, tree-sitter, ...)
│   ├── README.md
│   ├── alembic/                     # Migrations for the SQLite stores (registry/graph/gaps)
│   │   └── versions/
│   ├── tests/
│   │   ├── unit/                    # chunker, resolver, gap-detector unit tests
│   │   ├── integration/             # full ingest of fixture repos
│   │   └── fixtures/repos/          # tiny sample repos (py + ts) used in tests
│   └── archintel/
│       ├── __init__.py
│       ├── main.py                  # FastAPI app factory; mounts routers; lifespan/startup
│       ├── config.py                # Pydantic Settings (env-driven config)
│       ├── deps.py                  # FastAPI dependencies (get_engine, get_store, auth)
│       │
│       ├── api/                     # HTTP layer only — thin, validates & delegates
│       │   ├── __init__.py
│       │   ├── routes_index.py      # POST /index-repo
│       │   ├── routes_chat.py       # POST /chat (streaming)
│       │   ├── routes_status.py     # GET /repo-status/{repo_id}
│       │   ├── routes_gaps.py       # GET /repo-gaps/{repo_id}
│       │   ├── routes_graph.py      # GET /repo-graph/{repo_id}
│       │   └── errors.py            # Exception handlers → consistent error envelope
│       │
│       ├── core/                    # THE ENGINE — no FastAPI imports allowed here
│       │   ├── __init__.py
│       │   ├── engine.py            # ArchIntelEngine: index() / chat() / gaps() / graph()
│       │   │
│       │   ├── ingestion/
│       │   │   ├── cloner.py        # Shallow clone, SHA pinning, repo cache mgmt
│       │   │   ├── discovery.py     # File walk; .gitignore + include/exclude rules
│       │   │   ├── pipeline.py      # Orchestrates clone→parse→chunk→enrich→embed→store
│       │   │   └── commits.py       # last_modified_commit + timestamps via git blame/log
│       │   │
│       │   ├── chunking/
│       │   │   ├── base.py          # Chunker protocol; Chunk emission helpers
│       │   │   ├── python_chunker.py    # Python via stdlib `ast`
│       │   │   ├── treesitter_chunker.py # JS/TS/TSX/JSX via tree-sitter
│       │   │   ├── doc_chunker.py   # README/markdown/docs → doc chunks
│       │   │   └── registry.py      # language → chunker mapping
│       │   │
│       │   ├── graph/
│       │   │   ├── symbols.py       # Symbol table construction (per module + imports)
│       │   │   ├── callsites.py     # Extract call expressions from AST
│       │   │   ├── resolver.py      # Resolve call sites → chunk_ids (intra-repo)
│       │   │   ├── builder.py       # Assemble nodes/edges; fill calls_out/called_by
│       │   │   ├── store.py         # SQLite-backed graph store + neighbor queries
│       │   │   └── traversal.py     # N-hop expansion, subgraph extraction, export
│       │   │
│       │   ├── retrieval/
│       │   │   ├── retriever.py     # Vector search + metadata filter
│       │   │   ├── expander.py      # Call-graph context expansion (budgeted)
│       │   │   ├── ranker.py        # Re-rank seed + expanded context
│       │   │   └── context.py       # Assemble final context window + citations
│       │   │
│       │   ├── gaps/
│       │   │   ├── base.py          # GapDetector protocol; Gap scoring helpers
│       │   │   ├── coverage.py      # Untested / undocumented / orphan / no-error-handling
│       │   │   ├── consistency.py   # Docstring↔signature, doc↔code, test↔code drift
│       │   │   ├── staleness.py     # Stale docs / neighborhood / tests (commit-age based)
│       │   │   ├── scorer.py        # Combine detector outputs → ranked Gap list
│       │   │   └── runner.py        # Run all detectors over a repo index; persist
│       │   │
│       │   ├── reasoning/
│       │   │   ├── prompts.py       # System/user prompt templates (chat, gap, graph-explain)
│       │   │   ├── chat.py          # Orchestrate retrieve→expand→prompt→stream
│       │   │   └── intent.py        # Classify query (factual / relational / gap-shaped)
│       │   │
│       │   ├── providers/
│       │   │   ├── base.py          # LLMProvider & EmbeddingProvider protocols + types
│       │   │   ├── claude.py        # ClaudeProvider (primary)
│       │   │   ├── gemini.py        # GeminiProvider (fallback)
│       │   │   ├── ollama.py        # OllamaProvider (local)
│       │   │   ├── fallback.py      # FallbackLLMProvider (ordered chain + backoff)
│       │   │   ├── embeddings.py    # Embedding provider implementations
│       │   │   └── factory.py       # Build providers from config
│       │   │
│       │   ├── store/
│       │   │   ├── chroma.py        # ChromaDB collection mgmt + upsert/query
│       │   │   ├── registry.py      # Repo registry (SQLite): status, metadata
│       │   │   └── gapstore.py      # Persist/query Gap records
│       │   │
│       │   └── models/              # Pydantic models (the canonical data layer)
│       │       ├── chunk.py         # Chunk + ChunkType enum
│       │       ├── gap.py           # Gap + GapType/Severity enums
│       │       ├── graph.py         # GraphNode / GraphEdge / GraphSlice
│       │       ├── repo.py          # RepoRecord / RepoStatus / IndexRequest
│       │       ├── chat.py          # ChatRequest / ChatResponse / Citation
│       │       └── provider.py      # Completion / CompletionChunk / Capabilities
│       │
│       └── jobs/
│           ├── queue.py             # Background-job abstraction (in-proc → Celery/RQ later)
│           └── index_job.py         # Long-running index task + progress reporting
│
├── web/                            # Next.js (App Router) front end
│   ├── package.json
│   ├── next.config.mjs
│   ├── tsconfig.json
│   ├── tailwind.config.ts
│   ├── .env.local.example           # NEXT_PUBLIC_API_URL, etc.
│   ├── public/
│   └── src/
│       ├── app/
│       │   ├── layout.tsx
│       │   ├── page.tsx              # Landing: paste a repo URL → index
│       │   ├── repo/[repoId]/
│       │   │   ├── page.tsx          # Repo workspace shell
│       │   │   ├── chat/page.tsx     # Chat view
│       │   │   ├── gaps/page.tsx     # Gap dashboard
│       │   │   └── graph/page.tsx    # Architecture visualization
│       │   └── api/                  # (optional) route handlers / BFF proxy
│       ├── components/
│       │   ├── chat/                 # MessageList, Composer, CitationCard, StreamRenderer
│       │   ├── gaps/                 # GapTable, GapFilters, SeverityBadge
│       │   ├── graph/                # GraphCanvas (Cytoscape/Reactflow), NodeInspector
│       │   ├── index/                # RepoUrlForm, IndexProgress
│       │   └── ui/                   # Buttons, dialogs, primitives
│       ├── lib/
│       │   ├── api.ts                # Typed client over the FastAPI surface (uses shared/ts)
│       │   ├── sse.ts                # Streaming chat helper
│       │   └── hooks/                # useRepoStatus, useChat, useGaps, useGraph
│       └── styles/
│
├── extension/                      # Chrome extension (Manifest V3)
│   ├── package.json
│   ├── manifest.json                # MV3; host_permissions: github.com; side panel
│   ├── vite.config.ts               # Build (crxjs/vite plugin)
│   └── src/
│       ├── background/service_worker.ts  # Lifecycle, API calls, message routing
│       ├── content/github_inject.ts      # Detect current repo from the GitHub page
│       ├── sidepanel/                     # Chat UI shown beside github.com
│       │   ├── App.tsx
│       │   └── components/                # Reuses patterns from web/components/chat
│       ├── lib/api.ts                     # Same typed client (shared/ts)
│       └── popup/                         # Quick "index this repo" action
│
├── cli/                            # Python CLI (Typer)
│   ├── pyproject.toml               # Entry point: `archintel`
│   ├── README.md
│   └── archintel_cli/
│       ├── __init__.py
│       ├── main.py                  # Typer app; top-level options (--provider, --api/--local)
│       ├── commands/
│       │   ├── index.py             # `archintel index <url>`
│       │   ├── chat.py              # `archintel chat <repo>` (REPL)
│       │   ├── gaps.py              # `archintel gaps <repo>` (table output)
│       │   ├── graph.py             # `archintel graph <repo> [--export dot|json]`
│       │   └── status.py            # `archintel status <repo>`
│       ├── client.py                # Talk to a running backend OR embed core directly
│       └── render.py                # Rich tables / trees / progress
│
└── scripts/
    ├── gen_types.py                 # FastAPI → openapi.json → shared/ts types
    ├── seed_fixtures.py             # Build/refresh fixture repos for tests
    └── eval_gaps.py                 # Offline eval harness for gap-detector precision
```

## Key files at a glance

| File | One-line description |
|---|---|
| `backend/archintel/core/engine.py` | The single object every client talks to: `index/chat/gaps/graph`. |
| `backend/archintel/core/ingestion/pipeline.py` | Orchestrates the whole ingest flow (clone→…→store). |
| `backend/archintel/core/chunking/python_chunker.py` | Turns Python `ast` trees into canonical `Chunk`s. |
| `backend/archintel/core/chunking/treesitter_chunker.py` | Same for JS/TS via tree-sitter. |
| `backend/archintel/core/graph/resolver.py` | Resolves call sites to chunk ids — the heart of the call graph. |
| `backend/archintel/core/gaps/runner.py` | Runs all gap detectors and persists ranked gaps. |
| `backend/archintel/core/providers/fallback.py` | Claude→Gemini→Ollama chain. |
| `backend/archintel/core/store/chroma.py` | All ChromaDB access (collections, upsert, query). |
| `backend/archintel/core/models/chunk.py` | The canonical `Chunk` schema everything else references. |
| `shared/schema/openapi.json` | Source of truth for client types (web + extension). |
| `web/src/lib/api.ts` | Typed front-end client generated against the backend. |
| `extension/manifest.json` | MV3 config; binds the side panel to github.com. |
| `cli/archintel_cli/main.py` | CLI entry point (`archintel`). |

> **Layering rule:** `core/` must never import from `api/`, `jobs/`, or any web framework. Clients depend on `core`; `core` depends on nothing client-specific. This is what makes the Phase-8 SynapseOS adapter a thin wrapper.
