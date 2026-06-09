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

### Developer & user guides (docs 23–29)

Operational, contributor-facing, and end-user guides.

| # | Document | What it covers |
|---|----------|----------------|
| 23 | [Getting Started](docs/23-getting-started.md) | Prerequisites, 10-min setup, first index, per-interface dev loops, test suite, common issues, make targets, env-var reference |
| 24 | [Contributing & Extension Guide](docs/24-contributing.md) | Adding chunkers/gap detectors/providers/endpoints, code standards, layering rule, commit/PR conventions, tracker upkeep |
| 25 | [Prompt Library](docs/25-prompt-library.md) | Full text + rationale + failure modes of every prompt (system, chat, gap-explain, graph-narrate, intent, check-before-write); versioning & changelog |
| 26 | [Failure Modes & Recovery](docs/26-failure-modes.md) | Ingestion/query/storage/extension failures, defensive patterns, degraded modes, monitoring, recovery runbooks |
| 27 | [Performance Targets](docs/27-performance.md) | Indexing throughput + query latency targets, bottlenecks, benchmark scripts, regression policy, scale-out path |
| 28 | [**Operations Manual**](docs/28-operations-manual.md) | **How to run it:** start the backend + frontend, how `.env` + the Next proxy wire them, choosing providers, ports, data locations, troubleshooting (reflects what's built today) |
| 29 | [**User Guide**](docs/29-user-guide.md) | **How to use it:** index a repo, chat with citations, read the gaps dashboard, gap families/severity, tips & FAQ |

> Tooling: [`scripts/tracker.py`](scripts/tracker.py) auto-refreshes the live-metrics block of the [Phase Tracker](docs/10-phase-tracker.md) from real project state (`make tracker`).

## Quick Start

New here? Go straight to **[docs/23 — Getting Started](docs/23-getting-started.md)**. The 10-minute path:

```bash
git clone https://github.com/<your-org>/ArchIntel.git && cd ArchIntel
cp .env.example .env                 # set ANTHROPIC_API_KEY (the only Phase 0 requirement)
make setup                           # uv sync + pnpm install
docker compose up -d                 # backend (8000) + ChromaDB (8001)
curl -s localhost:8000/api/v1/healthz   # expect {"status":"ok",...}
uv pip install -e cli/               # then:
archintel index https://github.com/pallets/flask
archintel chat flask "How does request routing work?"
```

Full prerequisites, per-interface dev loops, and troubleshooting are in [docs/23](docs/23-getting-started.md).

## Interfaces

- **Web app** — Next.js frontend + FastAPI backend. Primary experience. ✅ built (Phase 2–4)
- **Chrome extension** — MV3 side-panel chat about the repo you're viewing on github.com, with an offline cache. ✅ built (Phase 5)
- **CLI** — `archintel index <url>` / `archintel chat <repo>` for terminal-native workflows; dual-mode (HTTP **or** in-process, no server). ✅ built (Phase 6)

## Core stack

- **Vector DB:** ChromaDB
- **LLM:** Multi-provider behind one interface — Claude, Groq, Gemini, Ollama — with a configurable fallback chain (e.g. `claude,gemini,ollama`) that fails over transparently. ✅ built (Phase 7)
- **Parsing:** Python `ast` for Python; `tree-sitter` for JS/TS (and future languages).

## Contributing

ArchIntel is built around three protocol-based extension points — **language chunkers**, **gap detectors**, and **LLM/embedding providers** — that you can add without touching the engine, plus the **layering rule** that keeps `core/` framework-free. Step-by-step guides, code standards, and PR conventions are in **[docs/24 — Contributing & Extension Guide](docs/24-contributing.md)**.

## Status

✅ **All 13 phases (0–10) implemented.** Backend + web app + Chrome extension + CLI + SynapseOS memory module, covering: AST chunking, call graph, negative-retrieval gap detection, architecture graph, repo health, cost tracking, a multi-provider fallback chain (Claude/Groq/Gemini/Ollama), diff-aware PR review, webhook re-index, multi-repo groups, and NL graph queries. **183 backend tests + 7 CLI tests pass; web + extension build green; mypy/ruff/import-linter/type-drift all green; gap-detector eval P/R/F1 = 1.0.** See the [Operations Manual](docs/28-operations-manual.md) and [User Guide](docs/29-user-guide.md); per-phase status is in the [Phase Tracker](docs/10-phase-tracker.md). Docs span **29 files** (01–29) plus tracker tooling (`scripts/tracker.py`). Remaining polish: the extension "PR Review" tab and a web NL-search bar (their backends are complete).

**Working today:** FastAPI backend (`/index-repo`, `/repo-status`, streaming `/chat`, `/chunks`, `/repo-gaps`, `/repo-health` + SVG badge, `/repo-graph`, `/cost/*`); Next.js web app with four workspace tabs — **Chat** (streaming, shiki citation cards), **Health** (0–100 score + sub-scores + sparkline + draggers + cost), **Graph** (interactive Cytoscape call/dependency graph with external deps, node inspector w/ gaps-on-node, "explain this graph"), **Gaps** (filterable dashboard). AST chunking (Python + JS/TS, statement-boundary oversize split), semantic + lexical embeddings, call-graph traversal + graph-expanded retrieval, negative-retrieval gap detection (all families) with chat injection + caller-halo, repo health scoring, and per-call cost tracking with optional caps. LLM via Groq or Claude. **Next:** Phase 5 (Chrome extension) → Phase 6 (CLI) → Phase 7 (Gemini/Ollama).
