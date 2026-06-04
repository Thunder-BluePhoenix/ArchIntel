# ArchIntel

**Chat with any GitHub repository — with AST-aware code chunking, call-graph traversal, negative retrieval (gap detection), and architecture visualization.**

ArchIntel ingests a GitHub repository, parses it into a structurally-aware knowledge base (not just text chunks), and lets you ask questions about it through a web app, a Chrome extension, or a CLI. Unlike pure-RAG code chatbots, ArchIntel understands *how the code connects* (call graphs), *what the code is missing* (negative retrieval / gap detection), and *how the system is shaped* (architecture diagrams).

It is designed from day one to be embeddable as a **codebase memory module** inside [SynapseOS](#synapseos-integration).

---

## Documentation

This repository currently contains **documentation only** — no implementation code yet. Read the docs in order:

| # | Document | What it covers |
|---|----------|----------------|
| 1 | [Project Overview](docs/01-project-overview.md) | What ArchIntel is, the problem, differentiation vs Greptile/Cursor, SynapseOS angle |
| 2 | [Architecture](docs/02-architecture.md) | Components, data flow, negative retrieval, call-graph traversal, LLM abstraction, ChromaDB schema |
| 3 | [Folder Structure](docs/03-folder-structure.md) | Monorepo layout: backend, web, extension, cli, shared |
| 4 | [Data Models](docs/04-data-models.md) | Pydantic models, ChromaDB metadata, the canonical Chunk schema |
| 5 | [API Design](docs/05-api-design.md) | All FastAPI endpoints with request/response shapes |
| 6 | [Pipeline Design](docs/06-pipeline-design.md) | Ingestion pipeline, AST chunking, embeddings, gap scoring, call-graph construction |
| 7 | [Phase Plan](docs/07-phase-plan.md) | Phases 0–8 from skeleton to SynapseOS module |
| 8 | [Tech Stack](docs/08-tech-stack.md) | Every dependency, version, and the reason for it |
| 9 | [Negative Retrieval Deep Dive](docs/09-negative-retrieval-deep-dive.md) | Intent classification, gap-injection budget, embedding-hole spec, query-time flow, freshness, call-graph interaction, RAG comparison |
| 10 | [Phase Tracker](docs/10-phase-tracker.md) | Living execution tracker: per-phase task checklists, exit criteria, decision/risk logs |

### Extended specifications (docs 11–22)

These deepen or extend specific subsystems; read after the core suite (1–10).

| # | Document | What it covers | Phase |
|---|----------|----------------|-------|
| 11 | [Evaluation Framework](docs/11-eval-framework.md) | Golden datasets, retrieval metrics, LLM-as-judge answer eval, gap-detector eval, regression baselines, schedule | 1/3 |
| 12 | [Re-index Strategy](docs/12-reindex-strategy.md) | Rename/move detection, diff algorithm, partial call-graph & gap invalidation, triggers, status | — |
| 13 | [Multi-Repo Support](docs/13-multi-repo.md) | RepoGroups, fan-out retrieval, cross-repo call graph, group API; non-breaking overlay | 10 |
| 14 | [Security Model](docs/14-security.md) | Threat model, token encryption, multi-user isolation, prompt-injection defense, cost protection, deployment modes | — |
| 15 | [Extension Offline/Degraded Mode](docs/15-chrome-extension-offline.md) | Failure modes, IndexedDB cache, degraded behaviors, sync, staleness UX | 5 |
| 16 | [Diff-Aware Chat (PR Review)](docs/16-diff-aware-chat.md) | Diff ingestion, ephemeral overlay, blast radius, gap delta, `/diff-chat`, PR tab | 9 |
| 17 | [Repo Health Score](docs/17-repo-health-score.md) | 0–100 score + sub-scores, history/trend, SVG badge, health API & UI | 3.5 |
| 18 | [Webhook-Triggered Re-index](docs/18-webhook-reindex.md) | GitHub webhook setup, signature validation, push diff re-index, coalescing, notifications | 9 |
| 19 | [NL Graph Queries](docs/19-nl-graph-queries.md) | NL→graph translation, graph intent classifier, `/graph-query`, confirmation UX | 10 |
| 20 | [Cost Tracking](docs/20-cost-tracking.md) | Per-provider pricing, cost_events, `/cost` API, caps, optimization, model tiering | 2.5/3 |
| 21 | [Chunking Quality Metrics](docs/21-chunking-quality-metrics.md) | Chunk/resolver metrics, thresholds & warnings, tuning, link into eval | 1/3 |
| 22 | [SynapseOS Memory Module](docs/22-synapseos-memory-module.md) | `CodebaseMemoryProvider` contract, StructuredRecall, check-before-write, episodic memory, provider handoff, local-first | 8 |

## Interfaces

- **Web app** — Next.js frontend + FastAPI backend. Primary experience.
- **Chrome extension** — chat about the repo you're currently viewing on github.com.
- **CLI** — `archintel index <url>` / `archintel chat <repo>` for terminal-native workflows.

## Core stack

- **Vector DB:** ChromaDB
- **LLM:** Multi-provider, abstracted behind a provider interface — Claude (primary) → Gemini (fallback) → Ollama (local/offline).
- **Parsing:** Python `ast` for Python; `tree-sitter` for JS/TS (and future languages).

## Status

📄 **Documentation phase.** Implementation begins at [Phase 0](docs/07-phase-plan.md#phase-0).
