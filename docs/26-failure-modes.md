# 26. Failure Modes and Recovery

> How ArchIntel fails and how it recovers. Builds on the ingestion pipeline ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)), the query path ([Architecture §2.2](02-architecture.md#22-data-flow-github-url--answer)), and the setup-time issues in [Getting Started §23.6](23-getting-started.md#236-common-issues-and-fixes). This doc is the operational counterpart: failures that happen *at runtime*, in production or during long jobs.

---

## 1. Philosophy

- **Fail loudly, recover gracefully.** A failure must produce a clear signal (a `FAILED` state with an `error` code, a structured log line, a user-visible message) — never a silent hang or a half-built index served as if complete.
- **Every failure mode has three things:** a **detection** mechanism (how the system knows), a **user-visible signal** (what the user/operator sees), and a **recovery procedure** (exact steps to get back to healthy).
- **Defensive patterns are documented once** (§6) so they're applied consistently — skip-and-continue, checkpoint/resume, subprocess isolation, idempotent upsert, graceful degradation. A new pipeline stage adopts the relevant pattern rather than reinventing error handling (enforced by the cross-cutting checklist, [doc 10](10-phase-tracker.md)).
- **Partial success is never silent.** The index is marked `READY` ([API §5.4](05-api-design.md#54-get-repo-statusrepo_id)) only on full success; any degraded outcome is recorded (e.g. "indexed without call graph") and surfaced.

---

## 2. Ingestion pipeline failures

Each below: **symptom · root cause · detection · recovery · defensive pattern.** Stages reference [§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step).

### a) Clone hangs on a very large repo (>500 MB)
- **Symptom:** job sits in `CLONING` indefinitely; no progress.
- **Root cause:** huge history/working tree; network stall.
- **Detection:** a wall-clock **clone timeout** (`CLONE_TIMEOUT_S`, default 300) and the `MAX_REPO_BYTES` cap ([doc 23 §23.8](23-getting-started.md#238-environment-variables-reference)) checked during fetch.
- **Recovery:** timeout → `FAILED` with `error="clone_timeout"`; the user can retry (cached partial is discarded) or raise the cap/size limit for that repo.
- **Defensive pattern:** **shallow clone** (`--depth`) + **partial clone** (`--filter=blob:none` then fetch needed blobs) + size cap enforced *before* full materialization, so an oversized repo is rejected fast, not after a 10-minute download ([§6.1 step 1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step), [doc 14 §14.6](14-security.md#146-cost-protection)).

### b) Clone fails on a private repo (token missing/expired)
- **Symptom:** `CLONING` → `FAILED` immediately.
- **Root cause:** no `GITHUB_TOKEN`, wrong scope, or expired token ([doc 14 §14.2](14-security.md#142-github-token-handling)).
- **Detection:** git auth error (401/403) from the clone subprocess, mapped to `error="github_auth"` / `error="github_token_expired"`.
- **Recovery:** user supplies/rotates the token ([doc 14 §14.2.3](14-security.md#142-github-token-handling)) and re-indexes. Mid-index expiry rolls back (index never marked `READY`, [doc 14 §14.2.3](14-security.md#142-github-token-handling)).
- **Defensive pattern:** validate token presence/scope for private repos *before* starting the job; never log the token (redaction filter, [doc 14 §14.2.1](14-security.md#142-github-token-handling)).

### c) File discovery produces 0 files
- **Symptom:** job reaches `CHUNKING` with nothing to chunk; `chunk_count=0`.
- **Root cause:** over-aggressive excludes, wrong `ref`, or genuinely empty repo.
- **Detection:** post-discovery assertion — file manifest length 0.
- **Recovery:** `FAILED` with `error="no_files_discovered"` and a hint listing the effective include/exclude globs + resolved `ref`, so the user can correct globs or ref. An empty repo is reported as such (not an error to retry blindly).
- **Defensive pattern:** discovery logs the counts (`discovered`, `excluded_by_gitignore`, `excluded_by_size`, `excluded_by_glob`) so a 0-file result is immediately diagnosable ([doc 21 §21.4](21-chunking-quality-metrics.md#214-thresholds-and-warnings)).

### d) AST parse fails on a file (malformed source / encoding)
- **Symptom:** one file can't be parsed.
- **Root cause:** syntax errors, non-UTF-8 encoding, partial file.
- **Detection:** the chunker's `chunk()` catches its own parse error and returns `[]` (per the `Chunker` contract, [doc 24 §24.2](24-contributing.md#2-how-to-add-a-new-language-chunker)).
- **Recovery:** **skip the file, continue the job.** The failure is logged (`stage=chunking file=… error=parse_failed`) and counted; the file is excluded from the index. The job never aborts for one bad file.
- **Defensive pattern:** **skip-and-continue** (§6.1) — file-level failures are isolated; the parse-failure count appears in chunking quality metrics ([doc 21](21-chunking-quality-metrics.md)) so a high rate is visible.

### e) tree-sitter segfault on malformed JS/TS
- **Symptom:** the *process* would crash (a native segfault, not a Python exception) — catastrophic because it kills the whole job.
- **Root cause:** a grammar bug on pathological input.
- **Detection:** the worker subprocess exits with a signal; the parent observes a non-zero/death signal.
- **Recovery:** the offending file is skipped (recorded `error="parser_crash"`), the subprocess is respawned, and the job continues.
- **Defensive pattern:** **subprocess isolation** (§6.6) — tree-sitter parsing for a batch of files runs in a **separate, restartable subprocess** so a segfault crashes only that worker, never the indexing job. This is the one place a Python try/except is insufficient (you can't catch a segfault in-process), so isolation is mandatory for native parsers.

### f) Embedding API rate limit hit mid-index
- **Symptom:** `EMBEDDING` slows or stalls; 429s in logs.
- **Root cause:** provider rate limit during a large batch ([§6.3](06-pipeline-design.md#63-embedding-strategy)).
- **Detection:** 429/`RetryableProviderError` from the embedder ([doc 24 §24.4](24-contributing.md#4-how-to-add-a-new-llm-provider)).
- **Recovery:** **exponential backoff** (`tenacity`, [§8.1](08-tech-stack.md)) per batch; if backoff is exhausted, the job **checkpoints** the chunks embedded so far and can **resume** from the first un-embedded chunk without redoing work.
- **Defensive pattern:** **checkpoint/resume** (§6.6) — embedding progress is durable (`content_hash`-keyed upserts mean already-embedded chunks are skipped on resume, [doc 12 §12.3](12-reindex-strategy.md#123-diff-algorithm)), so a rate-limit interruption costs only the in-flight batch.

### g) Embedding API returns wrong dimension
- **Symptom:** vectors don't match the collection's dimension; upsert rejected.
- **Root cause:** misconfigured/changed embedding model vs the collection's pinned `embedding_model` ([§2.6](02-architecture.md#26-chromadb-collection-schema)).
- **Detection:** dimension check on the first batch (compare returned vector length to the collection's recorded `dimension`).
- **Recovery:** `FAILED` with `error="embedding_dimension_mismatch"`; the fix is a **full re-index** under the correct/changed model (which creates a new collection, [doc 12 §12.6](12-reindex-strategy.md#126-re-index-triggers)) — never mix dimensions in one collection.
- **Defensive pattern:** assert dimension on batch 1 (fail fast before storing any mismatched vectors); per-collection `embedding_model` pin prevents silent mixing.

### h) ChromaDB upsert fails mid-batch
- **Symptom:** some chunks stored, some not, after a transient error.
- **Root cause:** transient I/O / lock / timeout.
- **Detection:** the upsert call raises; the batch's success set is known.
- **Recovery:** **idempotent retry** — re-upsert the whole batch keyed by `chunk_id`; already-stored ids are overwritten harmlessly, missing ones are added. No duplicates, no gaps.
- **Defensive pattern:** **idempotent upsert** (§6.6) — every write is keyed by a deterministic id ([Data Models §4.2](04-data-models.md#42-chunk)), so retrying any write is always safe.

### i) Call graph construction runs out of memory on a huge repo
- **Symptom:** `GRAPHING` killed (OOM).
- **Root cause:** holding the full symbol table + all edges in memory for a very large repo ([§6.4](06-pipeline-design.md#64-call-graph-construction)).
- **Detection:** memory watermark check / OOM signal.
- **Recovery:** **graceful degradation** — fall back to **streaming graph construction** (resolve and flush edges to the SQLite graph store in batches rather than all in memory); if even that exceeds `GRAPH_MEMORY_CAP`, **index without the call graph**: the repo is still marked `READY` but flagged `graph_available=false`, and chat falls back to vector-only retrieval (no graph expansion, [doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)).
- **Defensive pattern:** **graceful degradation** (§6.6) — the system delivers a *useful* (if reduced) result rather than failing entirely; the degraded mode is recorded and surfaced.

### j) git blame/log hangs or fails (shallow clone too shallow)
- **Symptom:** `last_modified_commit`/`last_modified_ts` can't be computed for some files.
- **Root cause:** shallow clone depth insufficient for blame; very large history ([§6.1 step 3](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)).
- **Detection:** blame subprocess error/timeout per file.
- **Recovery:** **skip commit metadata for affected files, continue.** Those chunks have `last_modified_commit=None`; **staleness gaps** that need timestamps are simply not computed for them ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)), and `staleness_confidence` is lowered ([doc 17 §17.2.3](17-repo-health-score.md#172-score-formula)). Optionally deepen the clone and retry blame.
- **Defensive pattern:** commit metadata is **optional enrichment**, not a hard dependency — its absence degrades staleness features only, never blocks indexing.

---

## 3. Query path failures

### a) Vector search returns 0 results
- **Symptom:** chat has no chunks to ground on.
- **Root cause:** query too specific, wrong language, or genuinely-absent concept.
- **Detection:** empty top-k result set.
- **Recovery:** **fallback** — broaden the search (lower the similarity floor, widen `top_k`) once; if still empty, attach a `RETRIEVAL CONFIDENCE NOTE` ([doc 25 §3 Rule 6](25-prompt-library.md#3-system-prompt--system_prompt_v1)) and let the model answer honestly that nothing relevant was found ([doc 09 §9.3](09-negative-retrieval-deep-dive.md#93-embedding-space-hole-detection-phase-9--future-work)). **User-visible:** "I couldn't find code closely matching this — it may not be implemented or may be named differently."
- **Defensive pattern:** never fabricate context; surface the emptiness.

### b) Call graph expansion exceeds token budget
- **Symptom:** expansion would overflow `C_code` ([doc 09 §9.2.1](09-negative-retrieval-deep-dive.md#921-token-budget-allocation)).
- **Detection:** running token total during expansion hits the budget.
- **Recovery:** **hard truncation** at the budget; expanded nodes beyond it are dropped (lowest-ranked first, [doc 09 §9.2.3](09-negative-retrieval-deep-dive.md#923-ranking-gaps-against-retrieved-chunks)). A citation/context note records "graph context truncated (N nodes omitted)" so the answer's incompleteness is acknowledged.
- **Defensive pattern:** budgeted expansion ([Architecture §2.4](02-architecture.md#24-call-graph-traversal-design)) — expansion is bounded by design; truncation is graceful and disclosed.

### c) LLM provider timeout (entire chain fails)
- **Symptom:** no answer; all of Claude→Gemini→Ollama failed ([Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)).
- **Detection:** the `FallbackLLMProvider` exhausts the chain (each raised `RetryableProviderError`).
- **Recovery:** return **`503 provider_unavailable`** ([API §5.3](05-api-design.md#53-post-chat)); the client may retry. The web/extension can show the **last cached answer** for that question if available ([doc 15 §15.3](15-chrome-extension-offline.md#153-degraded-mode-behaviors)). **User-visible:** "All model providers are currently unavailable — try again shortly."
- **Defensive pattern:** the fallback chain itself is the primary defense; cached-answer fallback in clients is the secondary.

### d) LLM returns malformed JSON (structured outputs)
- **Symptom:** intent classification ([doc 25 §7](25-prompt-library.md#7-intent-classification-prompt--intent_classify_prompt_v1)) or check-before-write ([§8](25-prompt-library.md#8-check-before-write-prompt--check_before_write_prompt_v1)) returns non-JSON/partial JSON.
- **Detection:** JSON parse error against the expected schema.
- **Recovery:** **parse-with-fallback** — retry **once** with an explicit format reminder appended ("Return ONLY valid JSON matching the schema"); on a second failure, fall back to the deterministic path (keyword/embedding intent classifier, [doc 09 §9.1.2](09-negative-retrieval-deep-dive.md#912-signals-that-raise-gap_shaped)) or a minimal default report.
- **Defensive pattern:** every structured-output call has a deterministic fallback; the LLM JSON is an optimization, never a single point of failure.

### e) LLM streaming cuts off mid-response
- **Symptom:** the SSE stream stops before a `done` event.
- **Root cause:** network drop, provider mid-stream error.
- **Detection:** stream closes without the terminal `done` chunk ([API §5.3](05-api-design.md#53-post-chat)).
- **Recovery:** the client (`web/src/lib/sse.ts`, extension) treats the partial answer as incomplete, shows a "response interrupted" affordance, and offers retry; already-streamed tokens + citations are preserved. **SSE reconnect** is attempted for transient drops.
- **Defensive pattern:** the stream protocol has an explicit terminal event, so "no `done`" is unambiguously detectable as a cutoff (not mistaken for a complete short answer).

### f) Gap injection causes context-window overflow
- **Symptom:** code + gaps would exceed the window.
- **Detection:** assembler tracks the total against the window before sending.
- **Recovery:** **budget enforcement** — gaps live in their own 15% sub-budget and are filled *after* code ([doc 09 §9.2.1](09-negative-retrieval-deep-dive.md#921-token-budget-allocation)); if the window is tight, **gaps are dropped first** (lowest `gap_rank` first), then the response notes `gaps_truncated:true`. Code context is never sacrificed for gaps.
- **Defensive pattern:** code-first fill + a separate gap ceiling guarantees absence signals can never overflow the prompt ([doc 09 §9.2](09-negative-retrieval-deep-dive.md#92-gap-injection-budget)).

---

## 4. Storage failures

### a) ChromaDB collection corrupted
- **Symptom:** queries against a repo's collection error or return garbage.
- **Detection:** a **startup integrity check** (collection opens + a sentinel query) and per-query error monitoring.
- **Recovery:** **re-index from the cached clone** if present (`REPO_CACHE_DIR`, fast — no re-clone), else re-clone and re-index. The graph/gap stores can also be **recomputed** (§4c). Collection re-creation is idempotent (per-repo collection, [§2.6](02-architecture.md#26-chromadb-collection-schema)).
- **Defensive pattern:** per-repo collection isolation means one corrupt collection never affects others; the cached clone makes recovery cheap.

### b) SQLite graph store locked (concurrent writes)
- **Symptom:** `database is locked` during concurrent re-index/query.
- **Root cause:** SQLite single-writer under concurrent access.
- **Detection:** the lock exception.
- **Recovery:** **WAL mode** (`PRAGMA journal_mode=WAL`) is enabled at init to allow concurrent readers with a writer; transient lock contention is handled with a short **bounded retry** (backoff). Per-`repo_id` job locking ([doc 12 §12.6.1](12-reindex-strategy.md#126-re-index-triggers)) prevents two writers for the same repo.
- **Defensive pattern:** WAL + bounded retry + per-repo serialization.

### c) SQLite database file deleted or corrupted
- **Symptom:** graph/registry/gap queries fail; the `.db` is gone or unreadable.
- **Detection:** open/integrity-check failure on startup.
- **Recovery:** the **graph and gaps are recomputable from the ChromaDB collections** (the chunks + their metadata are the source of truth for re-resolution, [§6.4](06-pipeline-design.md#64-call-graph-construction)/[§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)). A **recovery script** `scripts/rebuild_stores.py` rebuilds `nodes`/`edges`/`gaps` for every indexed collection (slower than the original index since it re-resolves, but needs no re-clone or re-embed). The registry's repo list is reconstructed from existing collection names (`repo_{repo_id}`).
- **Defensive pattern:** SQLite holds *derived* data; ChromaDB holds the durable chunks — so the relational stores are always rebuildable.

### d) Disk full mid-index
- **Symptom:** writes fail (clone, embed-store, or SQLite) with ENOSPC.
- **Detection:** a **pre-flight free-space check** before a job (estimate from repo size) and ENOSPC errors during writes.
- **Recovery:** the job aborts to `FAILED` with `error="disk_full"`; partial state is cleaned up (the index isn't marked `READY`, partial collection entries for this run are removed via the idempotent path). **Cleanup procedure:** `make clean` (caches, dist, `.report.json`) and prune `REPO_CACHE_DIR` of old clones; then retry.
- **Defensive pattern:** pre-flight space check + atomic "READY only on success" so a disk-full never yields a half-served index.

---

## 5. Chrome extension failures

(See [doc 15](15-chrome-extension-offline.md) for the full offline/degraded design; these are the acute failures.)

### a) Service worker terminated mid-session (MV3 lifecycle)
- **Symptom:** the background worker is evicted by Chrome; in-flight state lost.
- **Detection:** the side panel's message to the worker gets no response / a disconnect event.
- **Recovery:** the worker is **stateless-by-design** — durable state lives in IndexedDB ([doc 15 §15.2](15-chrome-extension-offline.md#152-local-cache-design)); on the next message Chrome respawns the worker, which **rehydrates** the active repo/session from storage. The panel re-renders from cache instantly, then re-syncs ([doc 15 §15.4](15-chrome-extension-offline.md#154-sync-strategy)).
- **Defensive pattern:** never hold session-critical state only in worker memory; persist to IndexedDB so respawn is transparent.

### b) Cross-origin request blocked (CORS misconfiguration)
- **Symptom:** extension API calls fail with CORS errors.
- **Detection:** fetch rejection with a CORS error in the worker console.
- **Recovery:** fix backend CORS config to allow the extension origin, and ensure `manifest.json` `host_permissions` include the backend host ([§8.3](08-tech-stack.md), [Phase 5 risks](07-phase-plan.md#phase-5)). Verified by an E2E test in CI.
- **Defensive pattern:** explicit allowed-origins config + host_permissions; tested, not assumed.

### c) Side panel loses connection to the background worker
- **Symptom:** panel actions don't reach the worker (port disconnected).
- **Detection:** the long-lived message port emits `onDisconnect`.
- **Recovery:** the panel **reconnects** — re-establishes the port (which respawns the worker if needed, §5a) and replays the pending action; cached data stays visible throughout ([doc 15 §15.3](15-chrome-extension-offline.md#153-degraded-mode-behaviors)).
- **Defensive pattern:** treat the port as disposable; always reconnect-and-retry rather than assuming a persistent channel.

---

## 6. Defensive code patterns

The reusable patterns referenced above. New code adopts the relevant one rather than inventing error handling.

| Pattern | What | Where it applies |
|---|---|---|
| **Skip-and-continue** | A file/item-level failure is caught, logged, counted, and skipped — **never aborts the job.** | parse failures (§2d), blame failures (§2j), any per-file work |
| **Checkpoint/resume** | Long operations persist progress at safe points (durable, id-keyed) so an interruption resumes from the last checkpoint, not the start. | embedding (§2f), large-repo indexing |
| **Subprocess isolation** | Unsafe native code runs in a separate, restartable process so a crash/segfault can't kill the job. | tree-sitter parsing (§2e), any native extension |
| **Idempotent upsert** | Every write is keyed by a deterministic id so retrying is always safe (overwrite, never duplicate). | ChromaDB upserts (§2h), graph/gap writes, re-index ([doc 12](12-reindex-strategy.md)) |
| **Graceful degradation** | When a component fails, deliver a reduced-but-useful result and **record the degraded mode**. | index-without-graph (§2i), chat-without-gaps (gap store unavailable), vector-only when graph absent, cached-answer in clients (§3c) |

**Degraded modes and their triggers (explicit):**

| Degraded mode | Trigger | Effect |
|---|---|---|
| index without graph | graph OOM (§2i) | `READY` + `graph_available=false`; chat uses vector-only retrieval |
| index without staleness | no commit timestamps (§2j) | staleness gaps + health staleness sub-score lowered-confidence ([doc 17](17-repo-health-score.md)) |
| chat without gaps | gap store unavailable/empty | retrieval proceeds; no gap injection ([doc 09](09-negative-retrieval-deep-dive.md)) |
| chat without citations | model omits markers | answer shown; citations empty + a quality flag (eval catches, [doc 11](11-eval-framework.md)) |
| extension cached-only | backend unreachable (§5) | read-only cached answers/gaps/graph ([doc 15 §15.3](15-chrome-extension-offline.md#153-degraded-mode-behaviors)) |

---

## 7. Monitoring and alerting

### Key metrics (production)

| Metric | Why | Source |
|---|---|---|
| **index job success rate** | the core pipeline's health | job outcomes / registry `state` |
| **index job p95 duration** | regression / scaling signal ([doc 27 §2](27-performance.md)) | per-stage timing logs |
| **chat p50 / p95 latency** | user-facing responsiveness ([doc 27 §3](27-performance.md)) | request timing logs |
| **provider error rate (per provider)** | detect a failing/throttled provider before the chain exhausts | provider wrapper ([doc 24 §24.4](24-contributing.md#4-how-to-add-a-new-llm-provider)) |
| **ChromaDB collection size growth** | capacity planning; degradation past ~1M vectors ([doc 27 §4](27-performance.md)) | store stats |
| **disk usage** | pre-empt disk-full (§4d) | host metric |

### Log lines to alert on (exact patterns)
Because logs are structured (`structlog`, [§8.1](08-tech-stack.md)), these are queryable by field, not regex-on-text:

| Alert | Match (structured fields) |
|---|---|
| pipeline aborts | `level=error stage=* error=clone_timeout\|disk_full\|no_files_discovered\|embedding_dimension_mismatch` |
| parser crash recovered | `event=parser_crash` (rate spike = a bad grammar/input class) |
| provider chain exhausted | `event=provider_chain_exhausted` |
| all-providers errors | `level=error component=provider error_rate>threshold` (derived) |
| store locked persistently | `event=sqlite_locked retries_exhausted=true` |
| degraded index shipped | `event=index_ready graph_available=false` (rate spike = capacity issue) |

Structured logs make these **queryable** (filter by `stage`, `repo_id`, `error`, `provider`) and let the per-stage timing fields feed the latency/duration metrics directly — no log parsing.

---

## 8. Recovery runbook

Each runbook: **diagnose → stop → fix → verify → resume.**

### "The index is stuck in EMBEDDING state"
1. **Diagnose:** check logs for the embedding stage — 429s (rate limit, §2f), dimension mismatch (§2g), or a stalled batch. Check provider error-rate metric.
2. **Stop:** if it's wedged (not just backing off), cancel the job (`jobs/queue.py` cancel by `repo_id`).
3. **Fix:** rate limit → wait / lower batch concurrency; dimension mismatch → correct `EMBEDDING_MODEL` (forces full re-index, §2g); provider down → switch embedder/provider.
4. **Verify:** `/healthz` shows the embedder reachable.
5. **Resume:** re-run `index-repo` (force not required — checkpoint/resume skips already-embedded chunks, §2f).

### "ChromaDB is returning errors on all queries"
1. **Diagnose:** run the startup integrity check; inspect `docker compose logs chromadb`; check disk (§4d).
2. **Stop:** stop writes (pause indexing).
3. **Fix:** if corrupted (§4a) → re-index affected collections from the cached clone; if disk-full → free space then restart the container; if a single collection → recreate just that one.
4. **Verify:** sentinel query on each repo's collection succeeds.
5. **Resume:** unpause indexing; `/healthz` `chroma: reachable`.

### "All LLM providers are failing"
1. **Diagnose:** `/providers` ([API §5.7](05-api-design.md#57-endpoint-summary)) + provider error-rate metric — is it auth (keys), quota, or network?
2. **Stop:** chat already returns `503` (§3c) — no action needed to halt damage.
3. **Fix:** rotate/repair keys; or pin a working provider via config / per-request `provider` override; or enable the local Ollama provider for an offline path ([§22.6](22-synapseos-memory-module.md)).
4. **Verify:** `/healthz` shows ≥1 provider reachable; a test `/chat` returns an answer with `provider_used` set.
5. **Resume:** normal operation; the fallback chain handles per-request failover again.

### "The graph store is locked"
1. **Diagnose:** logs show `sqlite_locked`; check for a concurrent re-index on the same repo.
2. **Stop:** ensure only one writer per repo (per-`repo_id` lock, [doc 12 §12.6.1](12-reindex-strategy.md#126-re-index-triggers)); cancel a duplicate job if present.
3. **Fix:** confirm WAL mode is on (§4b); if the file is wedged, the bounded-retry should clear it — if not, and the file is corrupt, run `scripts/rebuild_stores.py` (§4c).
4. **Verify:** a read query on `nodes`/`edges` succeeds.
5. **Resume:** re-enable indexing; queued re-indexes proceed serialized.
