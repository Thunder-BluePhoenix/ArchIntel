# 5. API Design

FastAPI. JSON over HTTP. All request/response bodies are the Pydantic models from [Data Models](04-data-models.md). The generated OpenAPI spec (`shared/schema/openapi.json`) is the source of truth for the TypeScript clients.

## 5.1 Conventions

- **Base path:** `/api/v1`.
- **Content type:** `application/json`, except `POST /chat` streaming responses which use `text/event-stream` (SSE).
- **IDs:** `repo_id` is deterministic (`hash(owner/name@embedding_model)`), so the same repo+embedder always yields the same id — clients can construct URLs before indexing finishes.
- **Auth (optional, deployment-dependent):** `Authorization: Bearer <token>`; BYO-LLM-key via `X-LLM-Key` / per-provider headers when running keyless server-side. Local/CLI/self-host can run no-auth.
- **Errors:** consistent envelope.

```json
{
  "error": {
    "code": "repo_not_ready",
    "message": "Repository is still indexing (state=embedding).",
    "details": { "repo_id": "…", "state": "embedding" }
  }
}
```

Standard codes: `validation_error` (422), `repo_not_found` (404), `repo_not_ready` (409), `provider_unavailable` (503), `rate_limited` (429), `internal_error` (500).

---

## 5.2 `POST /index-repo`

Kick off (or re-use) indexing of a repository. **Asynchronous** — returns immediately with a `repo_id` to poll.

**Request** — `IndexRequest`:
```json
{
  "repo_url": "https://github.com/pallets/flask",
  "ref": "main",
  "include_globs": [],
  "exclude_globs": ["**/node_modules/**", "**/dist/**"],
  "embedding_model": null,
  "force_reindex": false
}
```

**Response** `202 Accepted` — `IndexResponse`:
```json
{
  "repo_id": "a1b2c3d4",
  "state": "queued",
  "job_id": "job_8f2e",
  "poll_url": "/api/v1/repo-status/a1b2c3d4"
}
```

**Behavior**
- If the repo is already `READY` for the same `(url, ref, embedding_model)` and `force_reindex=false`, returns `200` with `state="ready"` immediately (no re-work).
- If currently indexing, returns the in-flight job (idempotent).
- `force_reindex=true` re-clones at latest `ref`, diffs by `content_hash`, and upserts only changed chunks.
- Validation failures (bad URL, private/unreachable repo, unsupported host) → `422`/`404`.

**Errors:** `422 validation_error`, `404 repo_not_found` (clone failed), `503 provider_unavailable` (embedder down).

---

## 5.3 `POST /chat`

Ask a question about an indexed repo. Streaming by default (SSE); set `stream:false` for a single JSON body.

**Request** — `ChatRequest`:
```json
{
  "repo_id": "a1b2c3d4",
  "message": "How does request routing work, and what calls the dispatcher?",
  "history": [
    {"role": "user", "content": "What web framework is this?"},
    {"role": "assistant", "content": "It's Flask…"}
  ],
  "provider": null,
  "top_k": 12,
  "expand_hops": 1,
  "include_gaps": true,
  "stream": true
}
```

**Response (stream)** `200 text/event-stream` — sequence of `ChatStreamEvent`:
```
event: citations
data: [{"chunk_id":"…","file":"src/flask/app.py","start_line":1402,"end_line":1460,
        "symbol_path":"flask.app.Flask.dispatch_request","score":0.83,"via":"vector"}, …]

event: token
data: {"delta":"Routing in this repo is handled by "}

event: token
data: {"delta":"`Flask.dispatch_request`, which …"}

event: done
data: {"answer":"…full text…","provider_used":"claude","model_used":"claude-opus-4-8",
       "usage":{"prompt_tokens":5210,"completion_tokens":640},"latency_ms":3120,
       "gaps_referenced":[]}
```

**Response (non-stream)** `200 application/json` — `ChatResponse`:
```json
{
  "repo_id": "a1b2c3d4",
  "answer": "Routing is handled by `Flask.dispatch_request`…",
  "citations": [
    {"chunk_id":"…","file":"src/flask/app.py","start_line":1402,"end_line":1460,
     "symbol_path":"flask.app.Flask.dispatch_request","score":0.83,"via":"vector"},
    {"chunk_id":"…","file":"src/flask/app.py","start_line":1361,"end_line":1399,
     "symbol_path":"flask.app.Flask.full_dispatch_request","score":0.71,"via":"graph"}
  ],
  "gaps_referenced": [],
  "provider_used": "claude",
  "model_used": "claude-opus-4-8",
  "usage": {"prompt_tokens":5210,"completion_tokens":640},
  "latency_ms": 3120
}
```

**Behavior**
- Pipeline: embed query → top-`k` vector search (scoped to `repo_id`) → **call-graph expansion** `expand_hops` (budgeted) → optional **gap injection** if the query is gap-shaped and `include_gaps` → prompt → provider (with fallback chain) → stream.
- `provider` forces a specific provider; otherwise the configured chain (Claude→Gemini→Ollama) is used and `provider_used` reports who answered.
- `citations` always reference real chunks; `via` shows how each entered context (`vector`/`graph`/`gap`) for transparency.

**Errors:** `409 repo_not_ready` (not `READY`), `404 repo_not_found`, `503 provider_unavailable` (entire chain failed), `429 rate_limited`.

---

## 5.4 `GET /repo-status/{repo_id}`

Poll indexing progress. Cheap; safe to poll on an interval (web/extension/CLI all use it).

**Response** `200` — `RepoStatus`:
```json
{
  "repo_id": "a1b2c3d4",
  "state": "embedding",
  "progress": 0.62,
  "step_detail": "embedding 2110/3400 chunks",
  "chunk_count": 3400,
  "edge_count": 0,
  "gap_count": 0,
  "error": null
}
```
- `state` walks the `RepoState` machine (`queued→cloning→parsing→chunking→graphing→embedding→detecting_gaps→ready`); `graphing`/gap counts populate as those phases complete.
- On failure: `state="failed"`, `error` set.

**Errors:** `404 repo_not_found`.

---

## 5.5 `GET /repo-gaps/{repo_id}`

Return ranked gaps from the negative-retrieval layer.

**Query params**
| Param | Type | Default | Meaning |
|---|---|---|---|
| `family` | enum | all | `coverage`/`consistency`/`staleness` |
| `type` | enum | all | specific `GapType` |
| `severity` | enum | all | minimum severity |
| `path` | str | — | filter to a file/dir prefix |
| `limit` | int | 50 | page size |
| `offset` | int | 0 | pagination |
| `sort` | enum | `score` | `score`/`severity`/`recency` |

**Response** `200`:
```json
{
  "repo_id": "a1b2c3d4",
  "total": 214,
  "counts_by_family": {"coverage": 130, "consistency": 51, "staleness": 33},
  "counts_by_severity": {"critical": 4, "high": 22, "medium": 88, "low": 100},
  "gaps": [
    {
      "gap_id": "g_77af",
      "type": "untested",
      "family": "coverage",
      "severity": "high",
      "score": 0.81,
      "title": "Public function `Flask.dispatch_request` has no test",
      "detail": "Exported method with high fan-in (called_by=14) and no incoming test edge.",
      "suggestion": "Add a unit test invoking dispatch_request with a routed request.",
      "primary_chunk_id": "…",
      "evidence": [{"chunk_id":"…","file":"src/flask/app.py","start_line":1402,"end_line":1460}],
      "impact": 0.74, "confidence": 0.9, "recency_factor": 0.0, "detector": "coverage.untested"
    }
  ]
}
```

**Behavior:** served from the cached gap store (computed post-index). Returns `409 repo_not_ready` if gaps haven't been computed yet (state < `detecting_gaps`).

**Errors:** `404 repo_not_found`, `409 repo_not_ready`.

---

## 5.6 `GET /repo-graph/{repo_id}`

Export the call/dependency graph (or a focused subgraph) for visualization.

**Query params**
| Param | Type | Default | Meaning |
|---|---|---|---|
| `level` | enum | `module` | `symbol` (function-level) or `module` (collapsed) |
| `focus` | str | — | `symbol_path` to center on |
| `depth` | int | 2 | hops around `focus` (ignored if no focus) |
| `direction` | enum | `both` | `out`/`in`/`both` for focused traversal |
| `include_external` | bool | false | include stdlib/3rd-party edges |
| `max_nodes` | int | 500 | cap (sets `truncated`) |

**Response** `200` — `GraphSlice`:
```json
{
  "repo_id": "a1b2c3d4",
  "level": "symbol",
  "focus": "flask.app.Flask.dispatch_request",
  "depth": 2,
  "nodes": [
    {"chunk_id":"…","name":"dispatch_request","symbol_path":"flask.app.Flask.dispatch_request",
     "file":"src/flask/app.py","type":"method","language":"python",
     "is_exported":true,"has_test":false,"in_degree":14,"out_degree":3,"centrality":0.061}
  ],
  "edges": [
    {"source":"…full_dispatch…","target":"…dispatch_request…","kind":"call","confidence":0.95,
     "external":false,"weight":1}
  ],
  "truncated": false,
  "stats": {"node_count": 38, "edge_count": 57, "external_edge_count": 0}
}
```

**Behavior**
- No `focus` + `level=module` → whole-repo module dependency graph (the default architecture view).
- `focus` set → subgraph centered on that symbol, `depth` hops in `direction`.
- `confidence` per edge lets the UI render uncertain (heuristically-resolved) edges differently.

**Errors:** `404 repo_not_found`, `409 repo_not_ready`, `422` (unknown `focus`).

---

## 5.7 Endpoint summary

| Method | Path | Purpose | Sync? |
|---|---|---|---|
| `POST` | `/index-repo` | Start/reuse indexing | Async (202 + poll) |
| `POST` | `/chat` | Ask a question (RAG + graph + gaps) | Streaming (SSE) |
| `GET` | `/repo-status/{repo_id}` | Indexing progress | Sync |
| `GET` | `/repo-gaps/{repo_id}` | Ranked gaps | Sync (cached) |
| `GET` | `/repo-graph/{repo_id}` | Graph/subgraph export | Sync |

### Auxiliary (non-required, useful early)
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/repos` | List indexed repos (registry) |
| `DELETE` | `/repos/{repo_id}` | Drop a repo's collection + stores |
| `GET` | `/chunks/{chunk_id}` | Fetch a single chunk (citation drill-down) |
| `GET` | `/healthz` | Liveness + provider/embedder reachability |
| `GET` | `/providers` | Which providers are configured + capabilities |
