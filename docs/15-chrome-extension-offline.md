# 15. Chrome Extension — Offline and Degraded Mode

> Extends the extension design in [Folder Structure §extension](03-folder-structure.md) and [Phase Plan Phase 5](07-phase-plan.md#phase-5). Defines how the side panel behaves when the backend is unreachable, slow, or the repo isn't indexed.

---

## 15.1 Failure modes

The extension is a thin client over the FastAPI surface ([API §5](05-api-design.md)). Unlike the web app (which a user only opens deliberately), the extension can be invoked on *any* GitHub page at any time, including when the backend is down or the page isn't even a repo. Four failure modes must be handled gracefully:

| # | Failure mode | Cause | Detectable via |
|---|---|---|---|
| F1 | **Backend unreachable** | server down, network offline, wrong API URL | `/healthz` ping fails / fetch rejects |
| F2 | **Backend slow** | indexing in progress (CPU-bound), LLM latency, cold start | request exceeds timeout |
| F3 | **Repo not yet indexed** | first visit to this repo | `/repo-status` → `404` or no record |
| F4 | **Non-GitHub page** | extension opened off github.com | content script finds no repo context |

Each maps to a distinct degraded behavior (§15.3). The design principle: **never show a blank panel or an unexplained spinner** — always show *something* (cached data, a clear CTA, or an honest status), and always tell the user how fresh it is.

---

## 15.2 Local cache design

The extension caches in **IndexedDB** (durable across browser restarts, unlike `chrome.storage.session`; larger quota than `chrome.storage.local`). Cache is keyed by `repo_id` so each repo's data is independent.

### 15.2.1 What is cached

| Data | Object store | Default retention | Rationale / limit |
|---|---|---|---|
| **Chat answers** | `chat_answers` | last **N=20** per repo (LRU) | answers are the highest-value thing to show offline; bounded so storage stays small |
| **Gap list** | `gaps` | latest snapshot per repo + `fetched_at` | gaps change slowly; one snapshot is enough |
| **Graph** | `graphs` | **module-level only**, latest per repo | symbol-level graphs are too large for IndexedDB and rarely needed offline |
| **Repo status** | `repo_status` | last known `RepoState` + `fetched_at` | lets the panel show "was READY 2h ago" instantly on open |
| **Health score** | `health` | latest score + sub-scores ([doc 17](17-repo-health-score.md)) | tiny; shows instantly |

### 15.2.2 IndexedDB schema

```js
// DB: "archintel-ext"  version: 1
db.createObjectStore("chat_answers", { keyPath: "id" });
//   { id: `${repo_id}:${msg_hash}`, repo_id, question, answer,
//     citations, provider_used, created_at, fetched_at }
db.createObjectStore("gaps", { keyPath: "repo_id" });
//   { repo_id, gaps: Gap[], counts, gaps_computed_at, fetched_at }
db.createObjectStore("graphs", { keyPath: "repo_id" });
//   { repo_id, slice: GraphSlice /* level=module */, fetched_at }
db.createObjectStore("repo_status", { keyPath: "repo_id" });
//   { repo_id, state, progress, health_summary, last_commit_sha, fetched_at }
db.createObjectStore("health", { keyPath: "repo_id" });
//   { repo_id, overall, sub_scores, computed_at, fetched_at }
```

Indexes on `repo_id` and `fetched_at` (for LRU eviction and TTL checks). All writes go through a `cache.put(store, record)` helper that stamps `fetched_at = Date.now()`.

### 15.2.3 Cache invalidation

- **TTL per data type** (soft — controls the "stale" badge, not deletion):

  | Data | TTL (fresh window) |
  |---|---|
  | chat answers | 24 h (answers can drift as the repo changes, but old answers are still informative) |
  | gaps | aligned with [gap freshness policy, doc 09 §9.5](09-negative-retrieval-deep-dive.md#95-gap-freshness) — fresh < 7 days, then "stale" badge |
  | graph | 7 days |
  | repo status | 5 min (status changes fast during indexing) |
  | health | 7 days |

  Past TTL, data is **still shown** but visibly marked stale (§15.5) — never silently dropped, because stale data beats no data in degraded mode.
- **Hard eviction.** LRU on `chat_answers` (cap 20/repo); size-based global cap (`MAX_CACHE_BYTES`, default ~25 MB) evicting oldest `fetched_at` across stores.
- **Manual clear.** A "Clear cache" action in the panel settings purges all stores (and a per-repo "forget this repo" clears just that key).
- **Invalidation on fresh data.** Any successful live response overwrites the cached record for that key (and bumps `fetched_at`).

---

## 15.3 Degraded mode behaviors

The panel resolves to a mode on every open and on every request outcome. Behavior per failure mode:

### F1 — Backend unreachable
- Show cached chat answers (read-only) with a **"Backend offline — showing cached data from {relative time}"** banner.
- **Disable the chat composer** (you can't ask a new question offline) with a tooltip explaining why; the input is greyed, not hidden.
- Show cached gaps and cached module-graph if present, each with their own freshness badge.
- A persistent "Retry connection" affordance pings `/healthz`; on success, switch to live mode and refresh.
- If **no cache** exists for this repo: show an offline empty-state — "Can't reach ArchIntel and nothing is cached for this repo yet. Reconnect to index it."

### F2 — Backend slow
- Requests carry a **timeout** (`REQUEST_TIMEOUT_MS`, default 8 s for chat first-token, 3 s for status/gaps).
- Show a loading state with a subtle elapsed indicator. If the timeout elapses, **fall back to cache** for that data type and show a "Taking longer than usual — showing last cached result; still trying…" banner while the request continues in the background. If the request later succeeds, the view updates and the banner clears.
- For chat specifically (streaming): if first-token exceeds the timeout, keep the stream open (it may just be a slow LLM) but reveal a "still working" indicator rather than failing — chat is allowed to be slow as long as bytes are flowing.

### F3 — Repo not yet indexed
- `/repo-status` returns `404`/no record → show an **"Index this repo"** CTA (the popup's primary action, [Folder Structure §extension](03-folder-structure.md)) with the detected `owner/name@ref`.
- No cache to show (never indexed) → the CTA *is* the whole panel; on click, fire `POST /index-repo` and switch to an indexing-progress view polling `/repo-status` ([API §5.2](05-api-design.md#52-post-index-repo)/[§5.4](05-api-design.md#54-get-repo-statusrepo_id)).
- If the repo *was* indexed before but the local cache was cleared, the `404` won't occur (the backend still has it) — normal live mode.

### F4 — Non-GitHub page
- Content script (`content/github_inject.ts`) finds no repo → the panel shows a neutral **"Open a GitHub repository to chat about it"** empty state. No errors, no cache, no requests fired.

### Partial-data handling (cross-cutting)
Data types are cached and fetched independently, so the panel handles partial availability per-tab:
- Gaps cached but graph missing → **show the Gaps tab, disable/empty the Graph tab** with "Graph not available offline."
- Chat answers cached but gaps missing → show chat history, Gaps tab shows "Reconnect to load gaps."
- Each tab reflects its own data's freshness independently; one stale tab doesn't gray out the others.

---

## 15.4 Sync strategy

```
ON PANEL OPEN:
  1. content script resolves repo (owner/name/ref)        # F4 check
  2. immediately render from cache (instant, no spinner)   # show last-known state
  3. lightweight reachability probe: GET /healthz (short timeout)
        reachable  → enter live mode; refresh stale data (§15.4.1)
        unreachable→ enter degraded mode F1 (cache already rendered)

WHILE OPEN & REACHABLE (background sync):
  - poll /repo-status on an interval (BG_SYNC_STATUS_MS, default 30 s)
    while state is non-terminal (indexing); back off to 5 min once READY
  - refresh gaps/health on open if their cache is past TTL (not on a tight loop — they change slowly)
  - never background-refresh chat answers (they're query-driven, not pollable)

ON ANY SUCCESSFUL RESPONSE:
  - write-through to the corresponding IndexedDB store (bump fetched_at)
```

### 15.4.1 Refresh-on-open policy
On entering live mode, the panel refreshes only data that is **past its TTL** (§15.2.3) — it doesn't re-fetch fresh data needlessly (saves backend load and cost, [doc 20](20-cost-tracking.md)). `repo_status` (5-min TTL) almost always refreshes; gaps/graph/health usually don't unless aged.

### 15.4.2 Reachability probe
`/healthz` ([API §5.7](05-api-design.md#57-endpoint-summary)) is the cheapest possible call — no auth-heavy work, returns provider/embedder reachability. The probe uses a short timeout (`HEALTHZ_TIMEOUT_MS`, default 2 s) so the panel decides live-vs-degraded fast and renders the right chrome immediately. The result is cached for a few seconds to avoid probing on every tab switch.

---

## 15.5 UX specifications

The hard UX requirement: **communicate staleness honestly without alarming the user.** Cached data is useful; the goal is to label it, not to make it feel broken.

### 15.5.1 Visual indicators for cached vs live data
- **Live data:** no badge (the default, calm state).
- **Cached, within TTL:** a small neutral clock icon + "updated {relative time}" in muted text. Non-alarming — implies "recent," not "broken."
- **Cached, past TTL (stale):** an amber dot + "may be outdated — {relative time}". Amber, not red — caution, not error.
- **Backend offline:** a single panel-top banner (not per-element red) stating offline status + cache age; individual cached elements keep their amber "stale" treatment.

### 15.5.2 "Refresh" button behavior in degraded mode
- A refresh control is always present in the panel header.
- **Live mode:** refresh re-fetches the current tab's data.
- **Degraded mode (F1):** refresh first re-runs the `/healthz` probe; if still unreachable, it shows a brief "Still offline" toast and leaves cache in place (does not clear it). If reachability is restored, it switches to live mode and refreshes — so the user has a manual recovery path without reopening the panel.
- The refresh icon shows a subtle spinner while a probe/fetch is in flight and never blocks reading the cached content beneath it.

### 15.5.3 Communicating stale data calmly
- Relative timestamps ("updated 2 hours ago") rather than absolute ones — easier to gauge freshness at a glance.
- Stale chat answers are shown in full (not truncated or dimmed to unreadability); only a small header line notes "from a cached session."
- The disabled composer in offline mode has explanatory helper text ("Reconnect to ArchIntel to ask new questions") so the disable is understood, not mysterious.
- No modal dialogs, no red error walls for the *expected* degraded states (F1–F4) — those are normal conditions, handled inline. Modals/red are reserved for genuine errors (e.g. a malformed response, an auth failure).

This keeps the extension useful on a flaky connection or while the backend is busy indexing — the user can still read prior answers, review known gaps, and see the module graph, with clear signals about how current each piece is.
