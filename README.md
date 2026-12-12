<div align="center">

# 🧠 ArchIntel

### Chat with any GitHub repository — and find what's *missing*.

**AST-aware code chunking · call-graph traversal · negative retrieval (gap detection) · architecture visualization · repo health · multi-provider fallback.**

`Python 3.11` · `FastAPI` · `ChromaDB` · `Next.js 14` · `Chrome MV3` · `Typer CLI` · `Claude · Groq · Gemini · Ollama`

**Status: ✅ all 13 phases (0–10) implemented · 237 backend + 8 CLI tests green · mypy/ruff/import-linter clean · real-repo gap precision 37% (flask/requests/httpx, [details](bench/README.md))**

<img src="docs/assets/demo.gif" alt="ArchIntel demo: index pallets/flask, open the Gaps tab (finds a flask test that can never fail), focus the call graph on render_template, then `git diff | archintel review flask --no-answer` shows the blast radius of a 2-line change" width="860">

<sub>Real run on <code>pallets/flask</code>, 34 s. The top gap is a real bug in flask's own test suite (<a href="bench/upstream/flask-unraised-assertion.md">write-up</a>).</sub>

[Quickstart](#-quickstart) · [Why it's different](#-why-its-different) · [Features](#-features) · [Architecture](#-architecture) · [Docs](#-documentation) · [Learning Guide](learning.md)

</div>

---

## 💡 What is this?

ArchIntel ingests a repository, parses it into a **structurally-aware** knowledge base — not just text chunks, but whole functions/classes, a call graph, and a map of what's missing — and lets you ask questions about it through a **web app**, a **Chrome extension**, a **CLI**, or as an embeddable **memory module**.

Unlike pure-RAG code chatbots, ArchIntel understands:
- **how the code connects** — call graphs, blast radius, dependency maps
- **what the code is missing** — untested code, stale docs, drift, dead code _(negative retrieval)_
- **how the system is shaped** — interactive architecture diagrams + natural-language graph queries

It's designed from day one to be embeddable as a **codebase memory module** inside a personal-OS host (the "SynapseOS" integration).

---

## 🎯 Why it's different

> You can run a vector search for code that *exists*. You **cannot** embedding-search for the **absence** of a thing — a function with no test, a docstring that no longer matches its code, a test that references a deleted symbol. That gap is ArchIntel's moat.

| Most "chat with code" tools | ArchIntel |
|---|---|
| Fixed-window text chunks | **AST chunks** — whole functions/classes, with signatures, decorators, call sites |
| Vector similarity only | Vector **+ call-graph expansion** — answers pull in callers/callees of matches |
| Answer what *exists* | Also detects what's **missing** (coverage/consistency/staleness gaps) |
| One LLM provider | **Fallback chain** — Claude → Gemini → Ollama, fails over transparently |
| A paragraph you re-read | Grounded answers with **`file:line` citations** + structured recall for agents |

---

## ⚡ Quickstart

```bash
git clone <repo-url> ArchIntel && cd ArchIntel
make setup                              # venv + backend install + .env
# add LLM_PROVIDER=groq + GROQ_API_KEY=gsk_... to .env   (Groq is free & fast)
make backend                            # FastAPI  → http://localhost:8000
cd web && npm install && npm run dev    # Next.js  → http://localhost:3000
```

Or stay in the terminal:

```bash
make cli
archintel index https://github.com/pallets/flask
archintel chat flask "How does request routing work?"
archintel gaps flask --severity high
git diff | archintel review flask --no-answer   # blast radius + tests + gap delta, no LLM
```

**Fully offline?** `LLM_PROVIDER=ollama` + the local embedder = zero external calls. Full setup in the **[Operations Manual](docs/28-operations-manual.md)**.

---

## ✨ Features

🧩 **AST chunking** — Python (`ast`) + JS/TS (`tree-sitter`); whole-symbol chunks, statement-boundary split for oversized functions.

🕸️ **Call graph** — symbols → resolver → builder → store; traversal expands retrieval; centrality + test coverage per node.

🕳️ **Gap detection (negative retrieval)** — three families, ten detectors: coverage (untested/undocumented/orphan/no-error-handling), consistency (docstring/doc/test/contract drift), staleness (doc/neighborhood/test). Scored and severity-bucketed. Seeded-fixture eval: P/R/F1 = 1.0, which only shows the detectors fire on planted gaps. On real code (flask, requests, httpx) the default detector set measures **37% precision** (95% CI 19–59%), up from 3% at v1. Noisy heuristics (`untested` via static reachability, regex security patterns, N+1, ...) are opt-in via `GAP_EXPERIMENTAL_DETECTORS=1`. See [bench/README.md](bench/README.md).

💬 **Grounded chat** — streaming, citation cards (`file:line`, `via=vector|graph|gap`), gap-aware injection + caller halo.

🩺 **Repo health** — 0–100 score from 4 sub-scores, time-series sparkline, draggers, embeddable SVG badge.

🗺️ **Architecture graph** — interactive Cytoscape map (module + symbol level, external deps), node inspector, **natural-language "ask the graph"** queries.

🔍 **Diff-aware PR review** — overlay a PR diff, compute **blast radius** + **gap delta** (introduced vs resolved), change-tagged citations. Surfaced in the Chrome extension's **PR Review** tab and `archintel review` (`--no-answer` skips the LLM: deterministic and offline).

🪝 **Webhook re-index** — HMAC-verified GitHub pushes auto-re-index, with coalescing.

🔗 **Multi-repo groups** — fan-out retrieval across services with provenance-tagged citations + inferred cross-repo edges.

💸 **Cost tracking** — per-call metering, pricing table, per-repo/provider/operation breakdowns, optional caps.

🔌 **Multi-provider** — Claude · Groq · Gemini · Ollama behind one protocol + a configurable fallback chain.

🧠 **SynapseOS memory module** — a thin `MemoryModule` adapter exposing `recall()` (structured chunks+graph+gaps, not prose), `check_before_write()`, and episodic memory — fully local-first.

---

## 🏗️ Architecture

```
                 ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
   interfaces →  │   Web (Next) │  │ Extension MV3│  │  CLI (Typer) │  │  SynapseOS   │
                 └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
                        └───────── all depend on ───────────┴─────────────────┘
                                              │
                                     ┌────────▼─────────┐
                                     │  ArchIntelEngine  │   ← the one façade
                                     └────────┬─────────┘
              ┌───────────────┬───────────────┼───────────────┬───────────────┐
              ▼               ▼               ▼               ▼               ▼
        ingestion        retrieval        reasoning         graph           gaps        ← core/ (framework-free)
        (chunk/embed)    (vector+graph)   (chat/diff)      (build/slice)    (detect/score)
              └───────────────┴──────── providers (claude/groq/gemini/ollama + fallback) ┘
                                              │
                              ┌───────────────┼───────────────┐
                              ▼               ▼               ▼
                          ChromaDB         SQLite          repo clones
                         (vectors)   (graph/gaps/health/    (on disk)
                                      cost/groups/episodes)
```

**The layering rule:** `core/` imports **no web framework** — every client (web, extension, CLI, SynapseOS) depends on `core`, never the reverse. It's enforced in CI by `import-linter`. This is why the CLI's in-process mode and the SynapseOS adapter are thin wrappers, not re-implementations — a fix in the engine fixes all four interfaces at once.

---

## 📁 Project structure

```
ArchIntel/
├── backend/archintel/
│   ├── core/              # the engine — framework-free (the layering rule)
│   │   ├── ingestion/     # clone → discover → chunk → embed pipeline
│   │   ├── chunking/      # python (ast) + tree-sitter + doc + naive chunkers
│   │   ├── graph/         # symbols → resolver → builder → store; slice; nlquery
│   │   ├── gaps/          # coverage / consistency / staleness detectors + scorer
│   │   ├── retrieval/     # vector + graph-expanded context assembly
│   │   ├── reasoning/     # chat orchestrator, intent, gap injection
│   │   ├── diff/          # diff-aware chat (parser/overlay/blast/gap-delta)
│   │   ├── multirepo/     # fan-out retrieval + cross-repo edges
│   │   ├── synapseos/     # MemoryModule adapter
│   │   ├── providers/     # claude/groq/gemini/ollama + fallback chain
│   │   ├── store/         # chroma + sqlite stores
│   │   ├── models/        # Pydantic models (the single data layer)
│   │   └── engine.py      # ArchIntelEngine — the façade
│   ├── api/               # FastAPI routes (thin; delegate to the engine)
│   └── tests/             # 183 tests (unit + integration)
├── web/                   # Next.js 14 app (Chat · Health · Graph · Gaps)
├── extension/             # Chrome MV3 (side-panel chat + PR Review)
├── cli/                   # Typer CLI (dual-mode: HTTP or in-process)
├── shared/ts/             # TS types generated from the backend (drift-checked)
├── docs/                  # 29 design docs + the living phase tracker
├── learning.md            # 📚 file-by-file walkthrough (start here to learn the code)
└── Makefile               # every dev command
```

---

## 🧰 Tech stack (and why)

| Layer | Choice | Why |
|-------|--------|-----|
| API | **FastAPI** | async, typed, auto OpenAPI |
| Data | **Pydantic v2** | one model layer → API + Chroma metadata + generated TS types |
| Vectors | **ChromaDB** (embedded) | one collection per repo, pinned to its embedder; no extra service |
| State | **SQLite** (WAL) | graph/registry/gaps/health/cost/groups/episodes — one file, embedded |
| Parsing | **`ast`** + **tree-sitter** | exact Python structure; pluggable grammars for JS/TS |
| LLM | **protocol + fallback** | Claude/Groq/Gemini/Ollama; swap or chain without touching the engine |
| Web | **Next.js 14** | App Router, RSC, same-origin dev proxy |
| Extension | **Vite + @crxjs** | MV3 manifest + HMR |
| CLI | **Typer + Rich** | ergonomic commands, pretty tables |

Full rationale: **[docs/08 — Tech Stack](docs/08-tech-stack.md)**.

---

## 📚 Documentation

| Start here | |
|---|---|
| 🚀 **[Operations Manual](docs/28-operations-manual.md)** | install, configure, run every interface |
| 📖 **[User Guide](docs/29-user-guide.md)** | how to actually use it |
| 📓 **[Learning Guide](learning.md)** | file-by-file walkthrough — *what is this, why this, why not that* (basic → advanced, interview-ready) |
| 🗺️ **[Phase Tracker](docs/10-phase-tracker.md)** | living build status, per-phase checklists, decision log |

**Design docs (01–27):** [Overview](docs/01-project-overview.md) · [Architecture](docs/02-architecture.md) · [Data Models](docs/04-data-models.md) · [Pipeline](docs/06-pipeline-design.md) · [**Negative Retrieval Deep Dive**](docs/09-negative-retrieval-deep-dive.md) · [Security](docs/14-security.md) · [Diff-Aware Chat](docs/16-diff-aware-chat.md) · [Health Score](docs/17-repo-health-score.md) · [Cost Tracking](docs/20-cost-tracking.md) · [SynapseOS Module](docs/22-synapseos-memory-module.md) — and more.

---

## 🤝 Contributing

ArchIntel has three protocol-based extension points you can add to **without touching the engine** — **language chunkers**, **gap detectors**, and **LLM/embedding providers** — plus the layering rule that keeps `core/` framework-free. Guides, code standards, and PR conventions: **[docs/24 — Contributing](docs/24-contributing.md)**.

```bash
make test && make lint && make typecheck && make layercheck   # the gates that must stay green
```

---

## 📜 License

This project is licensed under the terms of the [GNU General Public License v3.0](LICENSE) (GPL-3.0).

---

<div align="center">

_Built phase-by-phase against a 29-document design spec. Read [learning.md](learning.md) to understand every decision._

</div>
