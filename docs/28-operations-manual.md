# 28. Operations Manual — Running ArchIntel

> **The practical "how do I run this" guide.** Where the backend starts, where the frontend
> starts, how the environment wires them together, and how to choose providers. This
> reflects what is **actually built and verified today** (Phases 0–3). For the conceptual
> setup walkthrough see [Getting Started (doc 23)](23-getting-started.md); for end-user
> usage see [User Guide (doc 29)](29-user-guide.md).

---

## 28.1 The big picture — how the pieces connect

```
                 browser  http://localhost:3000
                    │
                    │  same-origin calls to /api/v1/*
                    ▼
        ┌───────────────────────────┐     Next.js rewrite proxy (next.config.mjs)
        │   Next.js web (port 3000) │ ── /api/:path*  →  http://127.0.0.1:8000/api/:path*
        └───────────────────────────┘
                    │
                    ▼
        ┌───────────────────────────┐     reads .env at repo root (Pydantic Settings)
        │   FastAPI backend (8000)  │
        │   = ArchIntelEngine       │
        └───────────────────────────┘
            │            │            │
            ▼            ▼            ▼
     ChromaDB        SQLite        LLM provider
     (vectors)    (registry +     (Groq | Claude)
     ./.archintel  graph + gaps)   + embedder
     /chroma       ./.archintel    (local hash |
                   /archintel.db    sentence-transformers)
```

Three processes, two of which you start: **the backend** (FastAPI) and **the web app**
(Next.js). ChromaDB runs *embedded inside the backend* by default (no separate process).
The browser only ever talks to the web app's origin; the web app proxies `/api` to the
backend, so there are no CORS issues in dev.

---

## 28.2 One-time setup

```bash
cd /Users/bluephoenix/ml_projs/ArchIntel

# 1. Python backend deps (creates .venv, installs backend + dev extras)
make setup            # = uv venv .venv && uv pip install -e "backend[dev]" && cp .env.example .env

# 2. (optional) real semantic embeddings — pulls torch, ~heavy
uv pip install -e "backend[semantic]"

# 3. Web deps
cd web && npm install && cd ..
```

`make setup` also copies `.env.example` → `.env` if you don't have one. **Edit `.env` and set
a provider key** (next section).

---

## 28.3 Wiring the environment

### 28.3.1 Backend env (`.env` at the repo root)

The backend reads `.env` at the **repo root** via `config.py` (`Settings`). The keys that
matter for running:

| Key | What it does | Typical value |
|---|---|---|
| `LLM_PROVIDER` | which chat model backend | `groq` (testing) or `claude` |
| `GROQ_API_KEY` | required when `LLM_PROVIDER=groq` | `gsk_…` |
| `ANTHROPIC_API_KEY` | required when `LLM_PROVIDER=claude` | `sk-ant-…` |
| `GROQ_MODEL` / `CLAUDE_MODEL` | model id | `llama-3.3-70b-versatile` / `claude-opus-4-8` |
| `EMBEDDING_PROVIDER` | how chunks are vectorized | `local` (default) or `sentence-transformers` |
| `EMBEDDING_MODEL` | embedder model id (pins the collection) | `hash-bow-512` / `all-MiniLM-L6-v2` |
| `BACKEND_PORT` | backend port | `8000` |
| `CHROMA_PERSIST_DIR` | embedded vector store path | `./.archintel/chroma` |
| `SQLITE_PATH` | registry + graph + gap store | `./.archintel/archintel.db` |
| `REPO_CACHE_DIR` | cloned repos cache | `./.archintel/repos` |
| `GITHUB_TOKEN` | only for private repos | `ghp_…` |

Minimal working `.env` for local testing with Groq:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key_here
EMBEDDING_PROVIDER=local
```

Full key reference: [doc 23 §23.8](23-getting-started.md#238-environment-variables-reference).

### 28.3.2 Web env (`web/.env.local`)

The web app needs to know where the backend is — used both for the dev proxy and (in
production) the build-time rewrite target.

```bash
cd web && cp .env.local.example .env.local
```

```dotenv
# web/.env.local
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

> **Use `127.0.0.1`, not `localhost`.** Node resolves `localhost` to IPv6 `::1`, while the
> backend listens on IPv4 — a mismatch causes `ECONNRESET` on the proxy. The default already
> uses `127.0.0.1`.
>
> **Next bakes rewrites at build time.** For `npm run dev` the value is read live. For a
> production `npm run build` + `npm run start`, set `NEXT_PUBLIC_API_URL` **before** building.

### 28.3.3 How a request flows

1. Browser calls `fetch("/api/v1/chat", …)` (same origin as the web app, port 3000).
2. `next.config.mjs` rewrites `/api/:path*` → `${NEXT_PUBLIC_API_URL}/api/:path*`.
3. The backend (port 8000) handles it via `ArchIntelEngine`, hitting ChromaDB + SQLite + the
   LLM provider.
4. Streaming chat (`/chat?stream=true`) returns Server-Sent Events; the web SSE client
   (`web/src/lib/sse.ts`) reads the `citations` → `token` → `done` frames.

---

## 28.4 Starting the backend

```bash
make backend
# = .venv/bin/uvicorn archintel.main:app --reload --port 8000 --app-dir backend
```

- Serves on `http://127.0.0.1:8000`, base path `/api/v1`.
- `--reload` restarts on changes under `backend/archintel/**` (not on `.env` changes — restart
  the process for those).
- ChromaDB runs embedded; state lands under `./.archintel/`.

**Verify it's up:**

```bash
curl -s localhost:8000/api/v1/healthz | python3 -m json.tool
# {"status":"ok","chroma":"reachable","registry":"reachable","providers":{"llm":"groq","embedder":"hash-bow-512"}}
```

`status: "ok"` ⇒ stores reachable. If `providers.llm` is set but a chat later fails, the key
is wrong/missing.

### Docker alternative

```bash
make stack       # docker compose up -d  (backend on 8000, Chroma embedded)
make down        # stop
```

(`docker-compose.yml` mounts `./.archintel` so state persists.)

---

## 28.5 Starting the frontend

**Dev (hot reload):**

```bash
cd web && npm run dev
# Next.js dev server on http://localhost:3000, proxying /api → 127.0.0.1:8000
```

**Production-style (what was used for E2E verification):**

```bash
cd web
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run build
npm run start          # http://localhost:3000
```

Open **http://localhost:3000**, paste a GitHub URL, and go. (See the [User Guide](29-user-guide.md).)

---

## 28.6 Full start sequence (copy-paste)

```bash
# terminal 1 — backend
cd /Users/bluephoenix/ml_projs/ArchIntel
make backend

# terminal 2 — web
cd /Users/bluephoenix/ml_projs/ArchIntel/web
npm run dev

# terminal 3 — sanity
curl -s localhost:8000/api/v1/healthz | python3 -m json.tool
open http://localhost:3000
```

Without the web app you can still drive everything over HTTP:

```bash
# index a repo (local path works offline; GitHub URL needs network)
curl -s -X POST localhost:8000/api/v1/index-repo \
  -H 'content-type: application/json' \
  -d '{"repo_url":"https://github.com/pallets/flask"}'

# poll status until "ready"
curl -s localhost:8000/api/v1/repo-status/<repo_id>

# chat (non-streaming)
curl -s -X POST localhost:8000/api/v1/chat \
  -H 'content-type: application/json' \
  -d '{"repo_id":"<repo_id>","message":"How does routing work?","stream":false}'

# gaps
curl -s "localhost:8000/api/v1/repo-gaps/<repo_id>?family=coverage&limit=20"
```

---

## 28.7 Choosing providers

### LLM (chat answers)

| `LLM_PROVIDER` | Needs | When to use |
|---|---|---|
| `groq` | `GROQ_API_KEY` | fast, cheap, great for dev/testing (open models) |
| `claude` | `ANTHROPIC_API_KEY` | highest answer quality |

Switch by editing `.env` and restarting the backend. `/healthz` shows the active provider.

### Embeddings (retrieval quality)

| `EMBEDDING_PROVIDER` | Needs | Quality |
|---|---|---|
| `local` (default) | nothing | lexical only — fine for the loop, weaker semantic recall |
| `sentence-transformers` | `uv pip install -e "backend[semantic]"` + `EMBEDDING_MODEL=all-MiniLM-L6-v2` | **real semantic search** — recommended for good answers |

> **Switching the embedder re-indexes from scratch.** The embedding model is part of a repo's
> identity (`repo_id`), so changing `EMBEDDING_PROVIDER`/`EMBEDDING_MODEL` creates a new
> collection — re-index the repo after switching. (This is by design: vectors from different
> models can't be compared.)

To run with semantic embeddings:

```dotenv
EMBEDDING_PROVIDER=sentence-transformers
EMBEDDING_MODEL=all-MiniLM-L6-v2
```

---

## 28.8 Where your data lives

Everything local lives under `./.archintel/` (gitignored):

| Path | Contents |
|---|---|
| `./.archintel/chroma/` | ChromaDB vector collections (one per repo) |
| `./.archintel/archintel.db` | SQLite: repo registry + call graph (nodes/edges) + gaps |
| `./.archintel/repos/` | cached shallow clones |

To wipe all indexed state and start fresh: `rm -rf ./.archintel` (or `make clean` for caches).
Migrations: `make migrate` (alembic) — the registry also self-heals its schema on startup.

---

## 28.9 Ports

| Service | Port | Override |
|---|---|---|
| Backend (FastAPI) | 8000 | `BACKEND_PORT` in `.env` (also pass `--port` / set the proxy target) |
| Web (Next.js) | 3000 | `next dev -p <port>` |
| ChromaDB server (optional) | 8001 | `CHROMA_PORT`; only with `make stack` server profile |

If you change the backend port, update `NEXT_PUBLIC_API_URL` in `web/.env.local` to match.

---

## 28.10 Common operational issues

| Symptom | Cause | Fix |
|---|---|---|
| Web shows network error / proxy `ECONNRESET` | `localhost`→IPv6 vs backend IPv4 | use `127.0.0.1` in `NEXT_PUBLIC_API_URL` (default); for prod, rebuild after setting it |
| `/healthz` ok but chat 502/503 | LLM key missing/invalid | set `GROQ_API_KEY` or `ANTHROPIC_API_KEY` in `.env`, restart backend |
| Answers find nothing relevant | local hash embedder (lexical) | switch to `sentence-transformers` + re-index (§28.7) |
| Port already in use | another process on 8000/3000 | change `BACKEND_PORT` / `next dev -p`, update proxy target |
| `chromadb` permission error | `./.archintel` not writable / created by Docker as root | `sudo chown -R "$USER" ./.archintel` or `rm -rf ./.archintel/chroma` |
| Private repo clone fails | no token | set `GITHUB_TOKEN` (scope `repo:read`) |
| Indexing a GitHub URL hangs | no network / huge repo | check connectivity; size caps apply (`MAX_REPO_BYTES`) |

More: [Getting Started §23.6](23-getting-started.md#236-common-issues-and-fixes) and
[Failure Modes (doc 26)](26-failure-modes.md).

---

## 28.11 What's runnable today vs upcoming

| Surface | Status |
|---|---|
| Backend API (`/index-repo`, `/repo-status`, `/chat`, `/chunks`, `/repo-gaps`, `/healthz`) | ✅ built (Phases 0–3) |
| Web app (landing · index progress · chat with citations · gaps dashboard) | ✅ built (Phase 2/3) |
| Call graph + graph-expanded retrieval + gap detection/injection | ✅ built (Phase 3) |
| Architecture visualization (graph view) | ⬜ Phase 4 |
| Chrome extension | ⬜ Phase 5 |
| CLI (`archintel …`) | ⬜ Phase 6 (use the HTTP API for now) |
| Gemini / Ollama providers + fallback chain | ⬜ Phase 7 (Groq + Claude available now) |

Live status is always in the [Phase Tracker (doc 10)](10-phase-tracker.md).
