<div align="center">

# 🛠️ ArchIntel — Operations Manual

**How to install, configure, and run every piece of ArchIntel.**

_Backend · Web app · Chrome extension · CLI — plus how the `.env` and the dev proxy wire them together._

</div>

---

## 0. TL;DR — running in 5 minutes

```bash
# 1. clone + enter
git clone <repo-url> ArchIntel && cd ArchIntel

# 2. one-time setup (creates .venv, installs the backend, copies .env)
make setup

# 3. add ONE LLM key to .env  (Groq is free + fast for testing)
#    LLM_PROVIDER=groq
#    GROQ_API_KEY=gsk_...

# 4. run the backend  (http://localhost:8000)
make backend

# 5. in a second terminal — run the web app  (http://localhost:3000)
cd web && npm install && npm run dev
```

Open **http://localhost:3000**, paste a GitHub URL (or a local path), and start chatting. That's it.

> No API key handy? Set `LLM_PROVIDER=ollama` and run a local model — ArchIntel works fully offline (see [§7](#7-offline--local-first)).

---

## 1. What runs where

```
┌─────────────────────────────────────────────────────────────────────┐
│                          YOUR MACHINE                                 │
│                                                                       │
│   web/  (Next.js :3000) ──/api/* rewrite──▶ backend (FastAPI :8000)   │
│   extension/ (Chrome MV3) ───direct fetch──────────▶                  │
│   cli/  (archintel) ──HTTP or in-process──────────▶  ArchIntelEngine  │
│                                                          │            │
│                                                          ▼            │
│                                        ./.archintel/  (all state)     │
│                                          ├─ chroma/      (vectors)    │
│                                          ├─ archintel.db (sqlite)     │
│                                          └─ repos/       (clones)     │
└─────────────────────────────────────────────────────────────────────┘
```

| Component | Tech | Port | Talks to backend via |
|-----------|------|------|----------------------|
| **Backend** | FastAPI + `ArchIntelEngine` (framework-free `core/`) | `8000` | — (it *is* the backend) |
| **Web** | Next.js 14 (App Router) | `3000` | same-origin `/api/*` → rewrite proxy → `127.0.0.1:8000` |
| **Extension** | Chrome MV3 (Vite + @crxjs) | — | direct `fetch` to the backend origin (CORS allow-all in dev) |
| **CLI** | Typer + Rich | — | `--api <url>` (HTTP) **or** default in-process (no server) |

Everything is **local-first**: vectors in embedded ChromaDB, all other state in one SQLite file, repo clones on disk. Nothing leaves your machine except LLM/embedding API calls (and those are $0 when you use Ollama + the local embedder).

---

## 2. Prerequisites

| Tool | Version | Why |
|------|---------|-----|
| **Python** | 3.11+ | backend + engine (`requires-python>=3.11`) |
| **[uv](https://github.com/astral-sh/uv)** | latest | fast venv + installs (`make setup` uses it) |
| **Node.js** | 18+ (tested on 20/25) | web app + extension build |
| **npm** | 9+ | web/extension package manager (we use npm, **not** pnpm) |
| **git** | any | cloning repos to index; diff-aware chat |
| **Ollama** _(optional)_ | latest | offline LLM (`ollama serve` + `ollama pull <model>`) |

---

## 3. Configuration — the `.env` file

`make setup` copies `.env.example` → `.env`. Every key is documented inline there; the essentials:

### 3.1 Pick a provider (the only hard requirement)

```ini
LLM_PROVIDER=groq            # claude | groq | gemini | ollama
GROQ_API_KEY=gsk_...         # required when LLM_PROVIDER=groq
# ANTHROPIC_API_KEY=sk-ant-... (for claude)   GEMINI_API_KEY=... (for gemini)
```

### 3.2 Fallback chain (resilience)

```ini
# Try each in order; advances on failure. Empty ⇒ just LLM_PROVIDER.
LLM_FALLBACK_CHAIN=claude,gemini,ollama
```

### 3.3 Embeddings

```ini
EMBEDDING_PROVIDER=local     # local (hash, zero-dep, lexical)  |  sentence-transformers (semantic)
EMBEDDING_MODEL=hash-bow-512 # for semantic: e.g. all-MiniLM-L6-v2 (needs the [semantic] extra)
```

> The default **local hash embedder** needs no extra install and runs offline — great for trying things out. For real semantic search, `uv pip install -e "backend[semantic]"` and set `EMBEDDING_PROVIDER=sentence-transformers`.

### 3.4 Key knobs (full list in `.env.example`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `SQLITE_PATH` | `./.archintel/archintel.db` | registry + graph + gaps + health + cost + groups + episodes |
| `CHROMA_PERSIST_DIR` | `./.archintel/chroma` | embedded vector store |
| `REPO_CACHE_DIR` | `./.archintel/repos` | cloned repositories |
| `BACKEND_PORT` | `8000` | FastAPI port |
| `GITHUB_TOKEN` | _(empty)_ | clone private repos |
| `GITHUB_WEBHOOK_SECRET` | _(empty)_ | required to accept signed webhook pushes ([§6](#6-webhooks)) |
| `COST_CAPS_ENABLED` | `false` | enforce per-repo / per-user spend caps |
| `SYNAPSEOS_MODE` | `false` | pin local providers, zero external calls ([§7](#7-offline--local-first)) |

---

## 4. Running each interface

### 4.1 Backend (FastAPI)

```bash
make backend
# ⇒ uvicorn archintel.main:app --reload --port 8000 --app-dir backend
```

Verify it's alive:

```bash
curl -s localhost:8000/api/v1/healthz
# {"status":"ok","chroma":"reachable","registry":"reachable","llm_provider":"groq",...}
```

Interactive API docs (FastAPI auto-generated): **http://localhost:8000/docs**.

### 4.2 Web app (Next.js)

```bash
cd web
npm install        # first time only
npm run dev        # ⇒ http://localhost:3000
```

**How it reaches the backend:** `web/next.config.mjs` rewrites `/api/*` → `http://127.0.0.1:8000/api/*`, so the browser makes same-origin calls (no CORS in dev). For production, set `NEXT_PUBLIC_API_URL` **before** `npm run build` (Next bakes rewrites at build time).

The web app has four workspace tabs per repo: **Chat**, **Health**, **Graph** (with a natural-language "Ask the graph" bar), and **Gaps**.

### 4.3 Chrome extension (MV3)

```bash
make extension      # ⇒ builds extension/dist
```

Then in Chrome: **`chrome://extensions` → enable Developer mode → Load unpacked → select `extension/dist`**. Browse to any `github.com/<owner>/<repo>`, click the ArchIntel icon, and open the side panel. On a **pull-request** page a **PR Review** tab appears (diff blast-radius + gap delta). The extension calls your backend directly — set its URL in the popup if it isn't `http://127.0.0.1:8000`.

### 4.4 CLI

```bash
make cli            # ⇒ uv pip install -e cli/   (installs the `archintel` command)

archintel index https://github.com/pallets/flask     # in-process (no server needed)
archintel chat flask "How does request routing work?"
archintel gaps flask --severity high
archintel graph flask --export dot | dot -Tsvg > graph.svg

# Or talk to a running backend instead of in-process:
archintel --api http://localhost:8000 chat flask "…"
```

`--local` (default) runs the engine in-process — the cleanest consumer of `core`, and the same path SynapseOS uses. `--api <url>` uses HTTP.

---

## 5. Indexing a repo (what happens)

Whether from the web, CLI, or extension, indexing runs one pipeline:

```
clone ─▶ discover files ─▶ AST chunk ─▶ build call graph ─▶ embed ─▶ detect gaps + health ─▶ READY
```

- **GitHub URL** → shallow-cloned into `REPO_CACHE_DIR` at a pinned commit.
- **Local path** → used in place (no clone) — great for indexing the repo you're working on.
- Re-indexing the same repo is **idempotent** (content-hash diff: only changed chunks are re-embedded).
- Progress is observable: web shows a live progress bar; CLI blocks with a spinner; `GET /repo-status/{id}` returns state + percentage.

---

## 6. Webhooks (auto re-index on push)

1. Set `GITHUB_WEBHOOK_SECRET` in `.env` and restart the backend.
2. In GitHub: **Settings → Webhooks → Add** → Payload URL `https://<your-host>/api/v1/webhooks/github`, content type `application/json`, secret = the same value, events = *push* (and *pull_request* if you like).
3. On a push to a **registered + tracked** repo, ArchIntel verifies the HMAC signature (forged → `401`, audited), then re-indexes. Rapid pushes **coalesce** to the latest commit.

---

## 7. Offline / local-first

ArchIntel can run with **zero external API calls**:

```ini
LLM_PROVIDER=ollama
OLLAMA_MODEL=llama3.1            # ollama pull llama3.1
EMBEDDING_PROVIDER=local        # or sentence-transformers (also local)
# — or, for the SynapseOS embedding posture —
SYNAPSEOS_MODE=true             # pins the Ollama code model, disables external calls
OLLAMA_CODE_MODEL=qwen2.5-coder
```

Start Ollama (`ollama serve`), pull a model, and everything — index, chat, gaps, graph, check-before-write — runs on local compute. All operations are metered as `local: true` ($0).

---

## 8. Make targets

| Command | Does |
|---------|------|
| `make setup` | venv + install backend + copy `.env` |
| `make backend` | run FastAPI (`:8000`, reload) |
| `make web` / `cd web && npm run dev` | run the Next.js dev server (`:3000`) |
| `make extension` | build the MV3 extension → `extension/dist` |
| `make cli` | install the `archintel` CLI |
| `make test` / `make test-cli` | backend test suite / CLI tests |
| `make lint` · `make typecheck` · `make layercheck` | ruff · mypy(strict on `core/`) · import-linter |
| `make gen-types` | regenerate `shared/ts` + `openapi.json` from the live app |
| `make tracker` | refresh the live-metrics block of the phase tracker |
| `make eval` | run the gap-detector eval harness |

---

## 9. Troubleshooting

| Symptom | Cause → Fix |
|---------|-------------|
| `healthz` shows `chroma: unreachable` | `CHROMA_PERSIST_DIR` not writable → check the path / permissions. |
| Web shows network errors | Backend not running, or wrong proxy target → start `make backend`; the proxy points at `127.0.0.1:8000` (IPv4, not `localhost`/IPv6). |
| `/chat` returns a provider error | Missing/invalid key for `LLM_PROVIDER` → set the right `*_API_KEY`, or add a `LLM_FALLBACK_CHAIN`. |
| Extension can't reach the backend | Set the backend URL in the extension popup; ensure it's in the manifest `host_permissions` (localhost/127.0.0.1 by default). |
| Indexing "failed" on a private repo | Set `GITHUB_TOKEN`. |
| Semantic search not improving results | You're on the default lexical hash embedder → install `[semantic]` + set `EMBEDDING_PROVIDER=sentence-transformers` (this triggers a one-time re-index). |
| Switched embedding model, old results linger | A collection is pinned to one embedder; switching creates a **new** collection → re-index. |

---

## 10. Where state lives (and how to reset)

Everything is under `./.archintel/`:

```bash
rm -rf .archintel        # full reset — forces a fresh index of everything
make clean               # caches only (pytest/ruff/mypy) — keeps your indexes
```

Per-repo deletion: the CLI/engine `forget(repo_id)` purges a single repo across all stores.

---

<div align="center">

**Next:** [User Guide →](29-user-guide.md) · [Phase Tracker](10-phase-tracker.md) · [Learning Guide](../learning.md)

</div>
