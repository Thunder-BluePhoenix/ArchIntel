# 16. Diff-Aware Chat (PR Review Mode)

> Builds on [Re-index Strategy (doc 12)](12-reindex-strategy.md), [Negative Retrieval (doc 09)](09-negative-retrieval-deep-dive.md), [API Design §5](05-api-design.md), and the [Chrome Extension (Phase 5)](07-phase-plan.md#phase-5). **Phase 9.**

---

## 16.1 Use case

A developer reviewing a pull request wants the codebase intelligence ArchIntel already has — call graph, gaps, retrieval — but **scoped to the change**. The user provides a PR URL (or two SHAs); ArchIntel fetches the diff, maps changed lines to chunks, retrieves context for each changed chunk, and supports questions answerable only against a diff:

- *"What new public functions were added without tests?"* → gap delta (§16.5)
- *"What is the blast radius of this change?"* → call-graph outward traversal (§16.4)
- *"What gaps did this PR introduce or resolve?"* → gap delta (§16.5)
- *"Explain what this PR does."* → diff-scoped retrieval + narrative

This turns ArchIntel from a "understand the whole repo" tool into a "understand *this change* in the context of the whole repo" tool — the highest-leverage moment for code intelligence is at review time.

---

## 16.2 Diff ingestion

### 16.2.1 Fetching the diff
Two input forms on `POST /diff-chat` (§16.6):
- **PR URL** → parse `owner/repo/pulls/{n}` → GitHub API `GET /repos/{owner}/{repo}/pulls/{n}/files` (paginated; returns per-file `patch` hunks, `status`, `additions`/`deletions`) and `GET .../pulls/{n}` for `base.sha` + `head.sha`.
- **base_sha + head_sha** → `git diff base..head` on the cached clone ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)), or the GitHub compare API.

The repo must already be indexed at (or near) `base_sha`; if the indexed SHA differs from `base_sha`, the overlay (§16.3) reconciles using the same diff machinery as [doc 12](12-reindex-strategy.md).

### 16.2.2 Mapping diff hunks to chunks
Each diff hunk touches a line range `[h_start, h_end]` in a file. A chunk owns lines `[start_line, end_line]` ([Data Models §4.2](04-data-models.md#42-chunk)). Mapping:

```
for hunk in diff_hunks(file):
    touched = [c for c in chunks(file)
               if overlaps([c.start_line, c.end_line], [hunk.new_start, hunk.new_end])]
    for c in touched:
        mark_changed(c, hunk)
```

A chunk is **CHANGED** if any hunk overlaps its line span. We map against the **new** (head) line numbers for added/modified content and the **old** (base) line numbers for deletions, using the patch's hunk headers (`@@ -old_start,old_len +new_start,new_len @@`).

### 16.2.3 Hunks spanning multiple chunks
A single hunk can overlap several chunks (e.g. an edit straddling two adjacent functions, or a large refactor). Handling:
- Every overlapped chunk is marked CHANGED and associated with the hunk (many-to-many `hunk ↔ chunk`).
- A hunk overlapping a chunk's **boundary region** (imports/module preamble, [§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) is attributed to the `MODULE` chunk.
- Hunks in regions that produce no chunk (blank lines, comments outside any symbol) are recorded as `unattributed_hunks` and noted in `diff_stats` so the review doesn't silently ignore them.

### 16.2.4 New files
A file added in the PR (`status: "added"`) has no chunks in the index. It is **chunked on the fly** ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) into ephemeral ADDED chunks (§16.3) so its new symbols participate in retrieval, blast-radius, and gap-delta — but they are **not persisted** to the main index (the PR isn't merged yet).

---

## 16.3 Diff-scoped index (ephemeral overlay)

The diff creates a **temporary overlay** on the existing index for the duration of the review session — it is **never written to the persistent ChromaDB collection or graph store**. This reuses the diff categories from [doc 12 §12.2.2](12-reindex-strategy.md#122-chunk-identity-strategy):

| Diff category | Overlay behavior |
|---|---|
| **CHANGED** | retrieve **both** versions: the old chunk from the persistent index (base) **and** the new chunk text from the diff (head), so the model can compare before/after. |
| **ADDED** | chunk + embed on the fly into an **in-memory ephemeral collection**; available for retrieval during the session only. |
| **DELETED** | flagged as removed; the old chunk is fetchable (for "what was here before") but marked `deleted` in context. |
| **MOVED / RENAMED** | resolved via fingerprint ([doc 12 §12.2.3](12-reindex-strategy.md#123-similarity-fingerprint-for-probable-renamesmoves)); edges carried for blast-radius. |
| **UNCHANGED** | served from the persistent index normally (provides surrounding context). |

The ephemeral overlay = persistent index (for context) + in-memory ADDED chunks + before/after pairs for CHANGED. It is held in the session, garbage-collected when the diff-chat session ends, and **does not pollute** the repo's real index, gaps, or call graph. This is the key safety property: reviewing a PR never mutates the indexed state of the base branch.

### 16.3.1 Overlay call graph
For blast-radius (§16.4), a **temporary call graph delta** is computed: changed/added chunks' call sites are re-resolved against `persistent_symbols ∪ overlay_symbols` using the partial-invalidation algorithm ([doc 12 §12.4](12-reindex-strategy.md#124-call-graph-partial-invalidation)) — but the resulting edges live only in the overlay. Crucially, **`called_by` edges from the persistent graph are read** to find who calls a changed function (callers usually aren't in the diff).

---

## 16.4 Blast radius analysis

For each changed chunk, traverse the call graph **outward via `called_by`** (callers — "who is affected if this changes") to a bounded depth:

```
blast_radius(changed_chunk):
    direct   = called_by(changed_chunk)                 # 1 hop — immediately affected
    indirect = union(called_by(c) for c in direct)      # 2+ hops — potentially affected
              \ direct \ {changed_chunk}
    return BlastRadius(
        changed_chunk = changed_chunk,
        direct_callers = direct,
        indirect_callers = indirect[:CAP],               # bounded (default 2 hops, capped count)
        test_coverage_of_callers = fraction(c.has_test for c in direct ∪ indirect),
    )
```

- **Direct callers (1 hop):** code that calls the changed symbol directly — immediately affected by a behavior/signature change.
- **Indirect callers (2+ hops):** transitively reachable — potentially affected; bounded by `BLAST_RADIUS_HOPS` (default 2) and a node cap, since deep transitive closure explodes.
- **`test_coverage_of_callers`:** what fraction of the affected callers have tests (`has_test`, [§6.4](06-pipeline-design.md#64-call-graph-construction)) — a risk signal: a wide blast radius with low test coverage is the dangerous case.

### 16.4.1 Presentation
The blast-radius report is summarized in the answer and as structured `blast_radius_summary` (§16.6):

> *"`Flask.dispatch_request` changed. **Direct blast radius: 14 callers** (incl. `full_dispatch_request`, `wsgi_app`). 2-hop: ~40 sites. **Only 6/14 direct callers have tests** — changing dispatch behavior is high-risk and under-tested on the calling side."*

This directly answers "what would break if X changed" — the relational question traditional RAG cannot answer ([doc 09 §9.7](09-negative-retrieval-deep-dive.md#97-negative-retrieval-vs-traditional-rag--comparison)).

---

## 16.5 Gap delta

The most actionable PR-review output: **which gaps did this change introduce or resolve?** Computed by running gap detectors ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) over the overlay and diffing against the base gap set.

```
gap_delta(repo_id, overlay):
    base_gaps    = gap_store.gaps_for(repo_id)                    # gaps at base SHA
    overlay_gaps = run_detectors(overlay_index)                   # gaps with the diff applied
    introduced = [g for g in overlay_gaps if not matches_any(g, base_gaps)
                  and g.primary_chunk_id in (ADDED ∪ CHANGED)]    # new gap on changed code
    resolved   = [g for g in base_gaps if not matches_any(g, overlay_gaps)
                  and g.primary_chunk_id in (CHANGED ∪ DELETED)]  # base gap now gone, on touched code
    return GapDelta(introduced=introduced, resolved=resolved)
```

- **Introduced:** e.g. a new exported function in the diff with no test (`UNTESTED`), or a docstring that now drifts from a changed signature (`DOCSTRING_DRIFT`). These are the review's actionable findings.
- **Resolved:** e.g. a previously-untested function the PR added a test for, or a stale doc the PR updated. Crediting resolved gaps makes the tool encouraging, not just a nag.
- Matching uses the gap natural key `(type, primary_chunk_id)` ([doc 11 §11.5.1](11-eval-framework.md#1151-metrics)), with rename/move-aware id reconciliation so "fixed by renaming" isn't misread as "deleted + new."

Gap delta is surfaced prominently (it's the headline of a review) as `gap_delta` (§16.6) and, in the extension, as a badge (§16.7).

---

## 16.6 API extension

### `POST /diff-chat`
```jsonc
// request
{
  "repo_id": "a1b2c3d4",
  "pr_url": "https://github.com/owner/repo/pull/42",   // OR base_sha + head_sha
  "base_sha": null,
  "head_sha": null,
  "message": "What new public functions were added without tests?",
  "history": [],
  "include_gaps": true,
  "stream": true
}
```
```jsonc
// response — same shape as /chat (ChatResponse / SSE, API §5.3) PLUS diff fields:
{
  "repo_id": "a1b2c3d4",
  "answer": "...",
  "citations": [ /* citations carry change_status: added|changed|deleted|unchanged */ ],
  "provider_used": "claude",
  "diff_stats": {
    "files_changed": 7, "chunks_changed": 11, "chunks_added": 4,
    "chunks_deleted": 1, "chunks_moved": 2, "unattributed_hunks": 3
  },
  "blast_radius_summary": {
    "total_changed": 11,
    "max_direct_callers": 14,
    "high_risk": [ { "chunk": "flask.app.Flask.dispatch_request",
                     "direct_callers": 14, "caller_test_coverage": 0.43 } ]
  },
  "gap_delta": {
    "introduced": [ { "type": "untested", "symbol": "app.api.new_endpoint",
                      "file": "app/api.py:120-150", "severity": "high" } ],
    "resolved":   [ { "type": "undocumented", "symbol": "app.util.parse",
                      "file": "app/util.py:8-30" } ]
  }
}
```

The endpoint reuses the chat pipeline ([doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)) but: (a) retrieval is scoped to the overlay with changed chunks force-included as seeds; (b) blast-radius and gap-delta are computed and attached; (c) citations gain `change_status`. Errors follow [§5.1](05-api-design.md#51-conventions): `404 repo_not_found`, `409 repo_not_ready`, `422` (bad PR URL / SHAs not found), `502` (GitHub API failure fetching the diff).

---

## 16.7 Chrome extension integration

On a GitHub **PR page** (`github.com/owner/repo/pull/N`), the content script (`content/github_inject.ts`, [Folder Structure §extension](03-folder-structure.md)) detects the PR context (distinct from a plain repo page):

- The side panel shows a **"PR Review" tab** alongside the regular chat tab. The PR tab is only present on PR pages.
- On open, it **auto-triggers diff ingestion** for the current PR (`POST /diff-chat` warm-up / `diff_stats` fetch), reusing the repo's existing index (auto-indexing the base first if needed, [§5.2](05-api-design.md#52-post-index-repo)).
- **Gap delta is shown prominently** at the top of the PR tab: a badge like **"⚠ 2 gaps introduced · ✓ 1 resolved"**, expandable into the introduced/resolved lists with file links.
- Below the badge: the blast-radius summary ("11 chunks changed; highest-impact: `dispatch_request`, 14 callers, 43% tested") and a chat composer scoped to the diff, so the reviewer can ask follow-ups ("show me the untested ones", "what calls the changed auth function").
- Degraded/offline behavior follows [doc 15](15-chrome-extension-offline.md): a previously-fetched gap delta for the same PR head SHA is cached and shown stale-flagged if the backend is unreachable.

---

## 16.8 Phase placement

**Phase 9**, after the Chrome extension lands in [Phase 5](07-phase-plan.md#phase-5). Dependencies:

| Depends on | For |
|---|---|
| [Re-index Strategy (doc 12)](12-reindex-strategy.md) | diff categorization, overlay construction, partial graph invalidation |
| [Gap detection (Phase 3)](07-phase-plan.md#phase-3) | running detectors over the overlay for gap delta |
| [Call graph (Phase 3)](07-phase-plan.md#phase-3) | blast-radius traversal |
| [Chrome extension (Phase 5)](07-phase-plan.md#phase-5) | the PR Review tab surface |
| [Negative Retrieval (doc 09)](09-negative-retrieval-deep-dive.md) | diff-scoped retrieval + gap injection |

Co-developed with [Webhook Re-index (doc 18)](18-webhook-reindex.md) (also Phase 9): the same `pull_request` webhook event that can trigger diff-aware review on open is registered there. Exit criteria are added to the [phase tracker (doc 10)](10-phase-tracker.md) Phase 9 section.
