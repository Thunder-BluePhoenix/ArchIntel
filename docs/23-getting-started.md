# 23. Getting Started — Local Development Setup

> Practical companion to [Tech Stack §8](08-tech-stack.md), [Folder Structure §3](03-folder-structure.md), and [Phase Plan Phase 0](07-phase-plan.md#phase-0). Gets you from a clean machine to indexing a repo and chatting with it. Targets the **Phase 0** slice (the minimum that runs end-to-end); later sections note features that light up in later phases.

---

## 23.1 Prerequisites

### 23.1.1 Required

| Tool | Version | Why | Verify |
|---|---|---|---|
| **Python** | 3.12.x | backend + core engine ([§8.1](08-tech-stack.md)) | `python3 --version` → `Python 3.12.x` |
| **Node.js** | 20 LTS | web + extension builds ([§8.2](08-tech-stack.md)) | `node --version` → `v20.x.x` |
| **Git** | ≥ 2.30 | cloning/blame in ingestion ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) | `git --version` → `git version 2.x` |
| **Docker + Compose** | Docker ≥ 24, Compose v2 | local stack (backend + ChromaDB) | `docker --version` and `docker compose version` |
| **uv** | ≥ 0.4 | Python dep/venv manager ([§8.5](08-tech-stack.md)) | `uv --version` → `uv 0.x.x` |
| **pnpm** | ≥ 9 | JS workspace manager ([§8.5](08-tech-stack.md)) | `pnpm --version` → `9.x.x` |

### 23.1.2 Optional but recommended

| Tool | Why | Verify |
|---|---|---|
| **Ollama** | local LLM + local embeddings, offline dev (Phase 7, [§22.6](22-synapseos-memory-module.md)) | `ollama --version`; `ollama list` |
| **GitHub PAT** | index private repos ([doc 14 §14.2](14-security.md#142-github-token-handling)) | `gh auth status` (if using `gh`) or test the token via `curl -H "Authorization: Bearer $TOKEN" https://api.github.com/user` |

One-shot check of everything:

```bash
for c in "python3 --version" "node --version" "git --version" \
         "docker --version" "docker compose version" "uv --version" "pnpm --version"; do
  printf '%-28s ' "$c:"; eval "$c" 2>/dev/null || echo "MISSING"
done
```

Expected (versions may differ in patch):

```
python3 --version:           Python 3.12.7
node --version:              v20.14.0
git --version:               git version 2.43.0
docker --version:            Docker version 24.0.7, build ...
docker compose version:      Docker Compose version v2.23.0
uv --version:                uv 0.4.18
pnpm --version:              9.7.0
```

### 23.1.3 Platform notes

- **macOS:** install via Homebrew — `brew install python@3.12 node@20 git uv pnpm`, Docker Desktop from docker.com, `brew install ollama` (optional). Apple Silicon is fully supported; tree-sitter wheels build natively.
- **Linux:** use your distro packages or the official installers. `curl -LsSf https://astral.sh/uv/install.sh | sh` for uv; `corepack enable pnpm` for pnpm; Docker Engine + the compose plugin. tree-sitter builds need `build-essential` / `gcc` + Python headers (`python3.12-dev`).
- **Windows:** **WSL2 is required.** Do all development inside an Ubuntu (or similar) WSL2 distro — install the Linux toolchain above inside WSL, run Docker Desktop with the WSL2 backend, and keep the repo on the WSL filesystem (`~/...`, not `/mnt/c/...`) for acceptable file-watch and git performance. Native Windows (non-WSL) is unsupported because tree-sitter grammar builds and the POSIX-y pipeline assumptions are not exercised there.

---

## 23.2 First-time setup (≈10 minutes)

### Step 1 — Clone

```bash
git clone https://github.com/<your-org>/ArchIntel.git
cd ArchIntel
```

Expected: a directory matching [Folder Structure §3](03-folder-structure.md) (`backend/`, `web/`, `extension/`, `cli/`, `shared/`, `docs/`).

**If it fails:** check network/SSH keys; for HTTPS use a PAT if the repo is private.

### Step 2 — Configure environment

```bash
cp .env.example .env
```

Open `.env` and set the **one hard requirement** for Phase 0:

```dotenv
ANTHROPIC_API_KEY=sk-ant-...        # required: the only key Phase 0 needs
```

Everything else has working defaults (full reference in [§23.8](#238-environment-variables-reference)). Leave the rest as-is for first run.

**If it fails (no key yet):** create one at the Anthropic console. To try without a hosted key, set `LLM_PROVIDER=ollama` and `EMBEDDING_PROVIDER=local` (requires Ollama running, [§23.6](#236-common-issues-and-fixes)) — fully offline, no `ANTHROPIC_API_KEY` needed.

### Step 3 — Install Python dependencies

```bash
uv sync                 # resolves + installs backend + cli into a managed venv from uv.lock
```

Expected: `uv` creates `.venv/`, installs FastAPI, ChromaDB, anthropic, tree-sitter + grammars, etc. ([§8.1](08-tech-stack.md)), ending with something like `Installed 87 packages in 4.2s`.

**If it fails:** see [§23.6](#236-common-issues-and-fixes) — most first-run failures are tree-sitter grammar builds (missing compiler) or uv not finding Python 3.12.

### Step 4 — Install web dependencies

```bash
pnpm install            # installs web/ + extension/ workspaces from pnpm-lock.yaml
```

Expected: `Done in 12.4s` with a populated `node_modules/` per workspace.

**If it fails:** ensure `corepack enable` ran (pnpm activated), and Node is v20.

### Step 5 — Start the local stack

```bash
docker compose up -d     # backend (8000) + ChromaDB (8001); add Ollama with --profile local
```

Expected:

```
✔ Container archintel-chromadb  Started
✔ Container archintel-backend   Started
```

**If it fails:** see [§23.6](#236-common-issues-and-fixes) (port conflicts, ChromaDB container crash).

### Step 6 — Verify everything is running

```bash
curl -s localhost:8000/api/v1/healthz | python3 -m json.tool
```

Expected ([API §5.7](05-api-design.md#57-endpoint-summary)):

```json
{
  "status": "ok",
  "providers": { "claude": "reachable", "embedder": "reachable" },
  "chroma": "reachable",
  "version": "0.0.0"
}
```

A `200` with `status: "ok"` means setup succeeded.

**If `providers.claude` is `unreachable`:** your `ANTHROPIC_API_KEY` is wrong/empty (see [§23.6](#236-common-issues-and-fixes)). The stack still starts; chat will fail until the key is valid.

---

## 23.3 Index your first repo

### Via the CLI (recommended first run)

Install the CLI in editable mode (Phase 6 surface, usable against the running backend):

```bash
uv pip install -e cli/        # exposes the `archintel` command
archintel index https://github.com/pallets/flask
```

Progress output (the `RepoState` machine, [API §5.4](05-api-design.md#54-get-repo-statusrepo_id) / [§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)):

```
Indexing pallets/flask @ main (a1b2c3d)
  ⠋ cloning           done   (3.1s)
  ⠙ parsing           done   (412 files)
  ⠹ chunking          done   (1,840 chunks)
  ⠸ graphing          done   (2,933 edges)          # Phase 3+
  ⠼ embedding         ████████████ 1840/1840  (28s)
  ⠴ detecting_gaps    done   (214 gaps)             # Phase 3+
  ✔ READY  repo_id=a1b2c3d4   (total 41s)
```

What each stage means: **cloning** (shallow clone, pin SHA) → **parsing** (file discovery + AST parse) → **chunking** (AST → `Chunk`s) → **graphing** (call-graph resolution, Phase 3+) → **embedding** (vectors → ChromaDB) → **detecting_gaps** (negative retrieval, Phase 3+). In Phase 0 the graphing/gaps stages are skipped.

Ask your first question:

```bash
archintel chat flask "How does request routing work?"
```

Expected output:

```
Routing in Flask is handled by `Flask.dispatch_request` (src/flask/app.py:1402-1460),
which looks up the matched rule on `request.url_rule` and calls the associated
view function. It is invoked by `full_dispatch_request` after preprocessing…

Sources:
  [1] src/flask/app.py:1402-1460   flask.app.Flask.dispatch_request   (vector, 0.83)
  [2] src/flask/app.py:1361-1399   flask.app.Flask.full_dispatch_request (graph)
  provider: claude · model: claude-opus-4-8 · 3.1s
```

### Via the web UI

1. Open `http://localhost:3000` (start it with `make web`, [§23.4b](#b-web-ui-development-loop)).
2. Paste `https://github.com/pallets/flask` into the URL box → **Index**.
3. Watch the progress view (same stages as above) until **READY**.
4. Open the chat view and ask "How does request routing work?" — answers stream with clickable citation cards ([Phase 2](07-phase-plan.md#phase-2)).

### Via the API directly

```bash
# 1. start indexing (async → returns a repo_id to poll)
curl -s -X POST localhost:8000/api/v1/index-repo \
  -H 'content-type: application/json' \
  -d '{"repo_url":"https://github.com/pallets/flask","ref":"main"}' | python3 -m json.tool
# → {"repo_id":"a1b2c3d4","state":"queued","job_id":"job_8f2e","poll_url":"/api/v1/repo-status/a1b2c3d4"}

# 2. poll status until "ready"
curl -s localhost:8000/api/v1/repo-status/a1b2c3d4 | python3 -m json.tool

# 3. chat (non-streaming for curl simplicity)
curl -s -X POST localhost:8000/api/v1/chat \
  -H 'content-type: application/json' \
  -d '{"repo_id":"a1b2c3d4","message":"How does request routing work?","stream":false}' \
  | python3 -m json.tool
```

The shapes match [API §5.2](05-api-design.md#52-post-index-repo), [§5.4](05-api-design.md#54-get-repo-statusrepo_id), and [§5.3](05-api-design.md#53-post-chat).

---

## 23.4 The inner loop for each interface

### a) Backend development loop

```bash
make backend            # uvicorn archintel.main:app --reload  (port 8000)
```

- **Logs:** structured (`structlog`, [§8.1](08-tech-stack.md)) to stdout — watch for the per-stage timing lines (`stage=embedding chunks=1840 ms=28100`) and request lines (`POST /chat repo_id=… latency_ms=…`). Errors print the envelope `code`/`message` ([API §5.1](05-api-design.md#51-conventions)).
- **Backend tests:** `make test-backend` (pytest over `backend/tests/`).
- **Regenerate shared types after API changes:** `make gen-types` (FastAPI → `shared/schema/openapi.json` → `shared/ts`, [§3 scripts](03-folder-structure.md)). Run this whenever you touch a Pydantic model or route, or the web/extension types drift.
- **Hot reload:** `--reload` watches `backend/archintel/**/*.py` and restarts on save. It does **not** restart on `.env` changes (restart the process), on `docker-compose.yml` changes (recreate the stack), or on changes under `web/`/`extension/`.

### b) Web UI development loop

```bash
make web                # next dev  (port 3000)
```

- **Proxy to backend:** `web/next.config.mjs` rewrites `/api/*` → `http://localhost:8000/api/*` so the browser talks to the backend without CORS in dev (`NEXT_PUBLIC_API_URL` overrides the target).
- **URL:** `http://localhost:3000`.
- **Web tests:** `make test-web` (component/unit tests in the web workspace).

### c) Chrome extension development loop

```bash
make extension          # vite build → extension/dist  (MV3, @crxjs, §8.3)
```

- **Load unpacked:** Chrome → `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `extension/dist`.
- **Reload after changes:**
  - Side-panel/popup UI (React) changes → just **refresh the panel** (Vite HMR rebuilds `dist`; reopen the panel).
  - **Manifest, background service worker, or content-script** changes → **full rebuild + extension reload** (click the reload ↻ on the extension card in `chrome://extensions`).
- **Inspect the background service worker:** on the extension card click **"service worker"** → opens DevTools for the worker (logs, network, lifecycle — see [doc 15](15-chrome-extension-offline.md) for MV3 lifecycle behavior).

### d) CLI development loop

```bash
uv pip install -e cli/      # editable install → `archintel` reflects local edits
archintel --help
```

`--help` shows:

```
Usage: archintel [OPTIONS] COMMAND [ARGS]...

  ArchIntel — chat with any GitHub repository.

Options:
  --provider [claude|gemini|ollama]   Force an LLM provider.
  --api URL / --local                 Talk to a running backend, or run the engine in-process.
  --help                              Show this message and exit.

Commands:
  index    Index a repository.
  chat     Chat with an indexed repository.
  gaps     List detected gaps.
  graph    Export the call/dependency graph.
  status   Show indexing status.
```

- **Against a local backend (default):** `archintel --api http://localhost:8000 index <url>`.
- **In-process (no server):** `archintel --local index <url>` — embeds `core` directly ([§22.7](22-synapseos-memory-module.md), validates the layering rule). Uses the same `.env` config; ChromaDB runs in embedded mode at `CHROMA_PERSIST_DIR`.

---

## 23.5 Running the test suite

```bash
make test               # everything: unit + integration (backend) + web
make test-unit          # fast unit tests only (chunkers, resolver, detectors, models)
make test-integration   # full ingest of fixture repos end-to-end
make eval               # the eval framework (doc 11): retrieval + gap eval on golden data
```

- **Fixture repos** live in `backend/tests/fixtures/repos/` ([Folder Structure §3](03-folder-structure.md), [doc 11 §11.2.3](11-eval-framework.md#1123-location--layout)): `sample-flaskapp/` (Python) and `sample-tsservice/` (TS). They are small, pinned-SHA repos with scripted commit histories (for staleness, [doc 11 §11.5.3](11-eval-framework.md#1153-seeding-known-gaps-for-recall)).
- **Add a new fixture repo:**
  1. Add the repo under `backend/tests/fixtures/repos/<name>/` (or a generator entry in `scripts/seed_fixtures.py`).
  2. If it backs golden eval, add records to `tests/fixtures/golden/*.jsonl` and seeds to `golden/seeds/<name>.seeds.json` ([doc 11 §11.2.5](11-eval-framework.md#1125-adding-new-entries-as-the-system-evolves)).
  3. Run `python scripts/seed_fixtures.py` to (re)build scripted histories, then `make eval` to confirm it indexes and scores.

---

## 23.6 Common issues and fixes

### tree-sitter grammar build fails on first install
**Cause:** no C compiler / Python headers, so the grammar native modules can't build ([§8.1](08-tech-stack.md), [doc 26 §2e](26-failure-modes.md)).
**Fix:**
- macOS: `xcode-select --install` (installs the command-line tools), then `uv sync` again.
- Linux (Debian/Ubuntu): `sudo apt-get install -y build-essential python3.12-dev`, then `uv sync`.
- Verify: `uv run python -c "import tree_sitter, tree_sitter_typescript; print('ok')"` → `ok`.

### ChromaDB embedded mode permission error
**Cause:** the persist dir (`CHROMA_PERSIST_DIR`, default `./.archintel/chroma`) isn't writable, or was created by the Docker container as root.
**Fix:** `sudo chown -R "$USER" ./.archintel` (or `rm -rf ./.archintel/chroma` to recreate), ensure the path is on the local filesystem (not a read-only mount), then re-run.

### Claude API key not found / wrong format
**Cause:** `ANTHROPIC_API_KEY` empty, not exported into the container, or not an `sk-ant-…` key.
**Fix:** confirm the line in `.env` (no quotes, no trailing space), `docker compose up -d --force-recreate backend` to reload env, then re-check `/healthz` → `providers.claude: "reachable"`.

### Port conflicts (8000 backend, 3000 web, 8001 ChromaDB)
**Cause:** another process holds the port (`lsof -i :8000`).
**Fix:** change ports in `.env` — `BACKEND_PORT`, `WEB_PORT`, `CHROMA_PORT` ([§23.8](#238-environment-variables-reference)) — then recreate the stack. `next.config.mjs` reads `NEXT_PUBLIC_API_URL` so the web proxy follows a changed backend port.

### docker-compose ChromaDB container fails to start
**Cause (common):** stale/corrupt persisted volume, or the host persist dir has bad perms, or insufficient Docker memory.
**Fix:** `docker compose logs chromadb` to read the error; `docker compose down -v` then `docker compose up -d` to recreate the volume; in Docker Desktop raise the memory limit if the log shows OOM.

### uv can't find Python 3.12
**Cause:** 3.12 isn't on PATH / not installed.
**Fix (pyenv):**
```bash
curl https://pyenv.run | bash          # then add pyenv to your shell rc per its output
pyenv install 3.12.7
pyenv local 3.12.7                     # writes .python-version in the repo
uv sync                                # uv now resolves to 3.12.7
```
Alternatively `uv python install 3.12` lets uv manage the interpreter directly.

---

## 23.7 Useful make targets (full reference)

| Group | Target | Description |
|---|---|---|
| **setup** | `make setup` | one-shot: `uv sync` + `pnpm install` + copy `.env.example` if no `.env` |
| setup | `make hooks` | install git pre-commit hooks (ruff/format) |
| **dev** | `make backend` | run FastAPI with `--reload` on port 8000 |
| dev | `make web` | run Next.js dev server on port 3000 |
| dev | `make extension` | build the Chrome extension to `extension/dist` |
| dev | `make stack` | `docker compose up -d` (backend + ChromaDB) |
| dev | `make stack-local` | stack **+** Ollama profile (offline LLM/embeddings) |
| dev | `make down` | `docker compose down` |
| dev | `make index REPO=<url>` | convenience wrapper for `archintel index <url>` |
| **test** | `make test` | all tests (unit + integration + web) |
| test | `make test-backend` | backend pytest suite |
| test | `make test-unit` | unit tests only |
| test | `make test-integration` | integration tests (fixture-repo ingest) |
| test | `make test-web` | web workspace tests |
| test | `make eval` | run the eval framework ([doc 11](11-eval-framework.md)) |
| test | `make bench` | run performance benchmarks ([doc 27](27-performance.md)) |
| **build** | `make build` | production build of web + extension |
| build | `make docker-build` | build the backend Docker image |
| **tools** | `make gen-types` | regenerate `openapi.json` + `shared/ts` types |
| tools | `make lint` | ruff lint (Python) + eslint (web) |
| tools | `make format` | ruff format + prettier |
| tools | `make typecheck` | mypy (strict on `core/`) + tsc |
| tools | `make tracker` | run `scripts/tracker.py` to refresh the phase tracker ([doc 24 §8](24-contributing.md#8-adding-to-the-phase-tracker)) |
| tools | `make clean` | remove caches, `dist/`, embedded Chroma, `.report.json` |

---

## 23.8 Environment variables reference

Every key in `.env.example`. **Required** = must be set for the listed phase to function; everything else has a working default.

| Key | Controls | Req? | Default | Example | Relevant from |
|---|---|---|---|---|---|
| `ANTHROPIC_API_KEY` | Claude provider auth ([§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) | **yes** (unless local) | — | `sk-ant-...` | Phase 0 |
| `LLM_PROVIDER` | primary provider | no | `claude` | `claude`/`ollama` | Phase 0 |
| `EMBEDDING_PROVIDER` | embedder selection ([§6.3](06-pipeline-design.md#63-embedding-strategy)) | no | `hosted` | `hosted`/`local` | Phase 0 |
| `EMBEDDING_MODEL` | embedder model id (pins the collection, [§2.6](02-architecture.md#26-chromadb-collection-schema)) | no | `voyage-code-3` | `voyage-code-3` | Phase 1 |
| `BACKEND_PORT` | FastAPI port | no | `8000` | `8080` | Phase 0 |
| `WEB_PORT` | Next.js port | no | `3000` | `3001` | Phase 2 |
| `CHROMA_PORT` | ChromaDB port (server mode) | no | `8001` | `8100` | Phase 0 |
| `CHROMA_PERSIST_DIR` | embedded ChromaDB path | no | `./.archintel/chroma` | `/data/chroma` | Phase 0 |
| `SQLITE_PATH` | graph/registry/gap stores ([§2.6](02-architecture.md#26-chromadb-collection-schema)) | no | `./.archintel/archintel.db` | `/data/ai.db` | Phase 0 |
| `REPO_CACHE_DIR` | cloned-repo cache ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) | no | `./.archintel/repos` | `/data/repos` | Phase 0 |
| `GITHUB_TOKEN` | clone private repos ([doc 14 §14.2](14-security.md#142-github-token-handling)) | no | — | `ghp_...` | Phase 0 |
| `MAX_FILES_PER_REPO` | discovery file cap ([doc 14 §14.6](14-security.md#146-cost-protection)) | no | `20000` | `50000` | Phase 0 |
| `MAX_REPO_BYTES` | repo size cap | no | `524288000` (500MB) | `1073741824` | Phase 0 |
| `CHUNK_OVERSIZE_TOKENS` | oversize-chunk threshold ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy), [doc 21 §21.5.3](21-chunking-quality-metrics.md#215-using-metrics-for-tuning)) | no | `1200` | `2000` | Phase 1 |
| `GOOGLE_API_KEY` | Gemini fallback ([§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) | no | — | `AIza...` | Phase 7 |
| `OLLAMA_HOST` | Ollama endpoint | no | `http://localhost:11434` | — | Phase 7 |
| `OLLAMA_MODEL` | local LLM model | no | `llama3.1` | `qwen2.5-coder` | Phase 7 |
| `OLLAMA_CODE_MODEL` | code model for SynapseOS mode ([§22.6](22-synapseos-memory-module.md)) | no | `qwen2.5-coder` | — | Phase 8 |
| `AUTH_MODE` | auth profile ([doc 14 §14.7](14-security.md#147-deployment-modes--their-security-profiles)) | no | `none` | `none`/`api_key`/`jwt` | Phase 7+ |
| `ARCHINTEL_API_KEY` | static API key (when `AUTH_MODE=api_key`) | no | — | `ak_...` | Phase 7+ |
| `ARCHINTEL_SECRET_KEY` | encryption key for tokens/secrets ([doc 14 §14.2](14-security.md#142-github-token-handling)) | yes if multi-user | — | 32-byte base64 | Phase 7+ |
| `JWT_PUBLIC_KEY` | JWT verification (when `AUTH_MODE=jwt`) | no | — | PEM | Phase 7+ |
| `MAX_INDEX_COST_USD` | per-repo index cost cap ([doc 20 §20.5](20-cost-tracking.md#205-cost-caps)) | no | `5.00` | `10.00` | Phase 2.5 |
| `MAX_USER_MONTHLY_USD` | per-user monthly cap | no | `50.00` | `200.00` | Phase 2.5 |
| `SYNAPSEOS_MODE` | pin local providers, disable external calls ([§22.6](22-synapseos-memory-module.md)) | no | `false` | `true` | Phase 8 |
| `WEBHOOK_MAX_BYTES` | webhook payload limit ([doc 18 §18.5](18-webhook-reindex.md#185-security)) | no | `2097152` | — | Phase 9 |
| `EPISODIC_MEMORY_ENABLED` | cross-session memory ([§22.4](22-synapseos-memory-module.md)) | no | `false` | `true` | Phase 8 |
| `LOG_LEVEL` | structlog level | no | `info` | `debug` | Phase 0 |

> The cross-cutting tracker item *".env.example matches all keys in config.py"* ([doc 10](10-phase-tracker.md)) keeps this table and the code in sync — every key here must exist in `config.py`'s `Settings` and vice versa.
