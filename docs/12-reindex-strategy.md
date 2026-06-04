# 12. Re-index Strategy

> Expands the re-index path sketched in [Pipeline §6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step) and the data flow in [Architecture §2.2](02-architecture.md#22-data-flow-github-url--answer). Touches [Data Models §4.5](04-data-models.md#45-repo--index-models) (`RepoRecord`/`RepoStatus`).

---

## 12.1 The problem with naive re-index

The base pipeline diffs by `content_hash`: re-clone, re-chunk, skip chunks whose `content_hash` is unchanged, re-embed the rest ([§6.1 re-index path](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)). This is correct and cheap for the common case (a few function bodies edited). It **breaks down — or becomes needlessly expensive — in four hard cases**:

### Hard case A — Renamed function
A function's body is byte-for-byte identical but its name changed (`get_user` → `fetch_user`). Because `chunk_id = hash(repo_id + path + symbol_path + content_hash)` ([Data Models §4.2](04-data-models.md#42-chunk)) and `symbol_path` changed, the `chunk_id` changes. Naive diffing sees **a delete + an insert** of identical code: it re-embeds a vector it already has, and — worse — **discards the call-graph edges** (`calls_out`/`called_by`) that pointed at the old id, even though the function is semantically the same node.

### Hard case B — Moved file
A file moves (`utils/auth.py` → `auth/tokens.py`) with no code change. `path` is in the `chunk_id` hash, so **every chunk in the file gets a new id**. Naive diffing treats the entire file as deleted-and-reinserted: full re-embed of unchanged code, full edge loss for the whole file. For a large file this is the most wasteful case.

### Hard case C — Refactored class (method moved between classes)
A method moves from `ServiceA` to `ServiceB`. Its `symbol_path` (`pkg.ServiceA.do` → `pkg.ServiceB.do`) and `parent_symbol` change; `content_hash` may be identical. Naive diffing loses the method's edges and its `parent_symbol` relationship, and may mis-attribute callers.

### Hard case D — Call-graph partial invalidation
When chunk X changes, naive re-index has no model of *which edges* are affected, so the safe-but-slow fallback is **re-resolving the entire call graph** ([§6.4](06-pipeline-design.md#64-call-graph-construction)) on every re-index — O(all chunks) work for a one-line change. Only the edges touching X (and edges that might now resolve differently because X moved/renamed) actually need re-resolution.

These four define the design target. The strategy below adds a **rename/move-detection layer** on top of content-hash diffing and a **partial call-graph invalidation** algorithm.

---

## 12.2 Chunk identity strategy

### 12.2.1 The three-part identity

We separate three notions that the single `chunk_id` previously conflated:

| Identity | Definition | Stable across |
|---|---|---|
| **`chunk_id`** | `hash(repo_id + path + symbol_path + content_hash)` | nothing — changes on any move/rename/edit (the storage key) |
| **`content_hash`** | `hash(normalized code body)` | rename + move (changes only on body edit) |
| **`logical_id`** | `hash(repo_id + symbol_path)` (path-independent within a package) | body edits + file moves *that preserve the symbol path* |

`chunk_id` remains the ChromaDB/storage key (idempotent upsert). `content_hash` and `logical_id` are the **two fingerprints** used to detect renames and moves. Both are already-cheap derivations of fields the chunker produces.

### 12.2.2 Definitions: new vs updated vs moved vs renamed

Given the old chunk set `OLD` (from the registry/graph store at the last indexed SHA) and the freshly-chunked new set `NEW`:

| Category | Condition | Meaning |
|---|---|---|
| **UNCHANGED** | `chunk_id ∈ OLD ∩ NEW` | identical path + symbol + body. Skip entirely. |
| **CHANGED** | same `logical_id`, same `path`, different `content_hash` | body edited in place. Re-embed + re-resolve its edges. |
| **MOVED** | same `content_hash` + same short symbol name, different `path` | code identical, file relocated (Hard case B/C). Migrate id, **preserve edges**. |
| **RENAMED** | same `content_hash` + same `path` (or same enclosing scope), different symbol name | identical body, new name (Hard case A). Migrate id, preserve edges, update `symbol_path`. |
| **ADDED** | no `content_hash` match and no `logical_id` match in `OLD` | genuinely new code. Embed + resolve fresh. |
| **DELETED** | `OLD` chunk with no match in `NEW` after the above categories are assigned | removed. Delete from Chroma + graph; invalidate dependent gaps/edges. |

### 12.2.3 Similarity fingerprint for probable renames/moves

The detector keys on `content_hash` equality first (exact-body match is a high-confidence rename/move signal), then falls back to a **near-duplicate fingerprint** for the realistic case where a rename *also* lightly edits the body:

- **Exact**: `content_hash` equal between a `DELETED`-candidate and an `ADDED`-candidate ⇒ MOVED/RENAMED with confidence 1.0.
- **Near**: a locality-sensitive fingerprint (e.g. a SimHash/MinHash over normalized tokens, stored as `body_simhash` on the node) within Hamming distance `RENAME_SIMHASH_MAX` (default 3 bits) ⇒ probable rename **and** edit; confidence scaled by similarity. Tie-broken by matching signature + same enclosing module.

```
detect_rename_move(deleted_candidates, added_candidates):
    for a in added_candidates:
        # 1. exact body match
        exact = [d for d in deleted_candidates if d.content_hash == a.content_hash]
        if exact:
            partner = pick_best(exact, a)        # same name → MOVED; same path → RENAMED
            yield link(partner, a, confidence=1.0)
            continue
        # 2. near-duplicate body match (rename + small edit)
        near = [d for d in deleted_candidates
                if hamming(d.body_simhash, a.body_simhash) <= RENAME_SIMHASH_MAX
                and d.signature == a.signature]
        if near:
            partner = argmin_hamming(near, a)
            yield link(partner, a, confidence=sim_score(partner, a))   # RENAMED+CHANGED
```

**On a detected rename/move, the action is: assign the new `chunk_id`, but carry the old node's call-graph edges forward** (re-pointing `source_id`/`target_id` from old id to new id in the `edges` table) instead of dropping and re-resolving them. The vector is re-used for exact body matches (no re-embed) and re-computed only for near matches (body changed). This is the entire payoff of the rename/move layer: edges and embeddings survive refactors that the naive diff would have destroyed.

> Renames/moves are **best-effort and confidence-tagged**, never assumed. If the fingerprint is ambiguous (multiple equally-near candidates), the system falls back to treating it as DELETE + ADD — correctness over cleverness, exactly as the resolver does for ambiguous calls ([§6.4 Phase C](06-pipeline-design.md#64-call-graph-construction)).

---

## 12.3 Diff algorithm

End-to-end, run after Steps 1–4 of the pipeline (clone → chunk) produce `NEW` ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)):

```
INPUT:  OLD = chunks/nodes from graph store at last indexed SHA
        NEW = freshly chunked set at new SHA
OUTPUT: categorized sets + a re-embed list + an edge-reresolve set

1. Index OLD and NEW by chunk_id, by content_hash, by logical_id.
2. UNCHANGED  = { c in NEW : c.chunk_id in OLD }                  # exact key hit
3. remaining_new = NEW \ UNCHANGED
   remaining_old = OLD \ UNCHANGED
4. CHANGED = { c in remaining_new : exists o in remaining_old with
               o.logical_id == c.logical_id and o.path == c.path }  # in-place edit
   (pair each; remove from remaining sets)
5. (MOVED, RENAMED) = detect_rename_move(remaining_old, remaining_new)  # §12.2.3
   (remove matched pairs from remaining sets)
6. ADDED   = remaining_new      # no match found
   DELETED = remaining_old      # no match found
7. RE-EMBED      = ADDED ∪ CHANGED ∪ (near-match RENAMED/MOVED)
   EDGE-RERESOLVE = ADDED ∪ CHANGED ∪ RENAMED ∪ MOVED   (see §12.4)
```

### 12.3.1 Per-category handling in the stores

| Category | ChromaDB | Graph store | Gap store |
|---|---|---|---|
| **UNCHANGED** | no-op | no-op | keep gaps |
| **CHANGED** | upsert (re-embed, new `chunk_id`, delete old id) | re-resolve outgoing edges; keep incoming until re-resolved | invalidate gaps on this chunk (§12.5) |
| **MOVED** | re-key: delete old id, upsert under new id (vector re-used if exact) | re-point edges old_id→new_id; update `file`/`path` | re-point gap `primary_chunk_id`; re-evaluate path-derived gaps |
| **RENAMED** | re-key (vector re-used if exact body) | re-point edges; update `name`/`symbol_path` | re-point gaps; re-eval docstring/test linkage |
| **ADDED** | upsert (embed fresh) | resolve outgoing + add as new resolution target for others | run detectors on it |
| **DELETED** | delete id | delete node + its edges; mark dependents for re-resolution | delete its gaps; cascade staleness (§12.5) |

**Re-embed only `ADDED + CHANGED + near-match RENAMED/MOVED`** — exact moves/renames re-use the existing vector. This is the core cost saving: a pure file move of a 40-chunk file performs **zero** embedding calls under this strategy versus 40 under the naive diff.

---

## 12.4 Call-graph partial invalidation

When chunk X changes, **which edges must be re-resolved?** Two directions are affected:

1. **Outgoing (X as source).** X's body changed → its call sites may have changed → its `calls_out` must be re-extracted and re-resolved.
2. **Incoming (X as target).** Other chunks call X by name; if X was renamed/moved/added/deleted, calls that previously did (or didn't) resolve to X may now resolve **differently**. So every chunk whose *unresolved or X-targeting* call sites could now bind to (or unbind from) X must be re-checked.

### 12.4.1 Affected-neighborhood algorithm

```
affected_sources(diff):
    S = set()
    # 1. chunks whose own body changed re-resolve their own out-edges
    S |= ADDED ∪ CHANGED ∪ RENAMED ∪ MOVED
    # 2. callers of any node that was renamed/moved/deleted/added may now resolve differently
    for x in (RENAMED ∪ MOVED ∪ DELETED):
        S |= callers_of(x)                      # direct in-edges from the OLD graph
    for x in (ADDED ∪ RENAMED ∪ MOVED):
        # any chunk with an UNRESOLVED call site whose name matches x's (new) name
        S |= chunks_with_unresolved_callsite_named(x.name)
    return S
```

Then: rebuild the symbol table (cheap; it's a dict over current chunks), and **re-run resolution only for the call sites of chunks in `S`** ([§6.4 Phases B–D](06-pipeline-design.md#64-call-graph-construction)). Edges entirely outside `S` (both endpoints unaffected) are untouched. After re-resolution, recompute `called_by`, degrees, and `centrality` only for nodes whose in/out edges changed.

This bounds re-resolution work to the *changed neighborhood* rather than the whole repo — the fix for Hard case D.

### 12.4.2 Partial vs full re-resolution threshold

Partial invalidation has bookkeeping overhead (computing `S`, repointing edges). Past a certain churn fraction, a clean full rebuild is simpler **and** cheaper:

```
churn_fraction = |ADDED ∪ CHANGED ∪ RENAMED ∪ MOVED ∪ DELETED| / |NEW|
if churn_fraction > REINDEX_FULL_GRAPH_THRESHOLD (default 0.30):
    full_resolution()        # rebuild entire call graph from scratch
else:
    partial_resolution(affected_sources(diff))
```

Rationale for **0.30**: below it, partial touches a clear minority of nodes and the edge-repointing bookkeeping pays off; above it the affected-neighborhood closure (callers of callers, unresolved-name matches) tends to fan out to most of the graph anyway, so the simpler full rebuild wins and avoids subtle partial-update bugs. The threshold is configurable and its choice is recorded in the [decision log](10-phase-tracker.md#5-decision-log).

---

## 12.5 Gap invalidation

Gaps are computed post-index and cached ([doc 09 §9.5](09-negative-retrieval-deep-dive.md#95-gap-freshness)). A re-index must invalidate exactly the gaps that could have changed — no more (wasteful) and no fewer (stale findings served as fact).

Three propagation tiers, from a changed-chunk set `Δ = ADDED ∪ CHANGED ∪ RENAMED ∪ MOVED ∪ DELETED`:

### 12.5.1 Direct invalidation
Gaps whose `primary_chunk_id ∈ Δ`. The subject chunk changed, so the gap must be recomputed (or for DELETED, removed). Trivial set lookup against the gap store.

### 12.5.2 Indirect (evidence) invalidation
Gaps whose `evidence[].chunk_id` or `related_chunk_id` references a chunk in `Δ`, even if `primary_chunk_id` did not change. Example: a `doc_code_drift` gap on a README block (`primary` = the doc, unchanged) whose evidence points at a code symbol that was just **renamed** — the drift may now be resolved (the doc now matches) or worsened. Found by reverse-indexing gaps by all referenced chunk ids.

### 12.5.3 Cascading (staleness) invalidation
Staleness gaps depend on the **commit-age relationship between a chunk and its call-graph neighborhood** ([§6.5 staleness detectors](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)). When any node in a chunk's neighborhood changes (new `last_modified_ts`), the chunk's `stale_neighborhood` verdict can flip even though the chunk itself didn't change. Propagation:

```
invalidate_gaps(diff):
    Δ = ADDED ∪ CHANGED ∪ RENAMED ∪ MOVED ∪ DELETED
    invalid = set()
    invalid |= gaps_where(primary_chunk_id in Δ)                    # direct
    invalid |= gaps_where(any evidence/related chunk in Δ)          # indirect
    # cascading: staleness gaps on the graph neighbors of changed nodes
    for x in Δ:
        for nbr in graph.neighbors(x, hops=1):                      # callers + callees
            invalid |= staleness_gaps_where(primary_chunk_id == nbr)
    delete(invalid)                          # remove the stale gap records
    rerun_detectors_for(Δ ∪ neighbors_touched_by_cascade)           # recompute just these
    # gaps not in `invalid` are carried forward unchanged
```

Only the invalidated subset's detectors re-run; the rest of the gap store is preserved. After recomputation, `gaps_computed_at`/`gaps_commit_sha` ([doc 09 §9.5.3](09-negative-retrieval-deep-dive.md#953-api-surface-for-gap-age)) are updated to the new SHA. If `churn_fraction > REINDEX_FULL_GRAPH_THRESHOLD` (§12.4.2), gaps are recomputed wholesale alongside the full graph rebuild.

---

## 12.6 Re-index triggers

| Trigger | Mechanism | Diff scope |
|---|---|---|
| **Manual** | `force_reindex=true` on `POST /index-repo` ([API §5.2](05-api-design.md#52-post-index-repo)). | Diff vs last indexed SHA. |
| **Automatic (webhook)** | GitHub `push` event → `POST /webhooks/github` → diff re-index ([doc 18](18-webhook-reindex.md)). | Changed files since `last_commit_sha`. |
| **Scheduled** | Configurable cron per repo (for repos without webhooks). | Diff vs last indexed SHA; no-op if HEAD unchanged. |
| **Embedding-model change** | Detected when requested `embedding_model` ≠ collection's pinned model. | **Always full re-index** — vectors are incomparable across embedders, and the `repo_id` itself changes ([Architecture §2.6](02-architecture.md#26-chromadb-collection-schema)), so it is effectively a fresh index into a new collection. No diffing. |

The embedding-model rule is non-negotiable: mixing vectors from two embedders in one collection silently corrupts similarity. Per-collection `embedding_model` pinning ([§4.8](04-data-models.md#48-chromadb-metadata-what-is-stored-vs-what-is-reconstructed)) enforces it.

### 12.6.1 Concurrency
If a re-index is requested while one is in progress for the same repo, the new request is **queued, not dropped** (the latest queued request supersedes earlier queued ones — only the newest SHA matters). Implemented in `jobs/queue.py` with a per-`repo_id` lock. See also [doc 18 §4](18-webhook-reindex.md) for webhook-specific queueing.

---

## 12.7 Re-index status reporting

`RepoStatus` ([Data Models §4.5](04-data-models.md#45-repo--index-models)) and `RepoRecord` are extended with re-index telemetry so the UI can distinguish a fresh index from an incremental one and show what changed:

```python
class RepoStatus(BaseModel):
    # ... existing fields (state, progress, step_detail, counts, error) ...
    last_commit_sha: str | None = None       # SHA currently indexed
    previous_commit_sha: str | None = None    # SHA before this re-index (None for fresh)
    reindex_reason: Literal["fresh", "manual", "webhook", "scheduled",
                            "embedding_model_change"] | None = None
    is_reindex: bool = False                  # True if this run is incremental
    chunks_added: int = 0
    chunks_changed: int = 0
    chunks_moved: int = 0
    chunks_renamed: int = 0
    chunks_deleted: int = 0
    chunks_unchanged: int = 0
    edges_reresolved: int = 0
    graph_rebuild_mode: Literal["partial", "full"] | None = None
    gaps_invalidated: int = 0
```

### 12.7.1 Web UI: re-index vs fresh-index progress

- **Fresh index** (`is_reindex=false`): the standard full progress bar over the `RepoState` machine ([API §5.4](05-api-design.md#54-get-repo-statusrepo_id)) — "Cloning… Parsing… Embedding 2110/3400…".
- **Re-index** (`is_reindex=true`): a compact "Updating index" view showing the diff summary instead of a from-zero bar — e.g. *"Re-indexing `flask` (webhook): +4 added · 7 changed · 2 moved · 1 deleted · 3380 unchanged. Re-embedding 11 chunks · partial graph rebuild · 6 gaps recomputed."* Because incremental re-index touches few chunks, this typically completes in seconds, and the summary tells the user *exactly* what moved — far more useful than a progress bar that jumps straight to 100%.
- The `reindex_reason` badge (`manual` / `webhook` / `scheduled`) tells the user *why* it ran, which matters most for webhook-triggered re-indexes the user didn't initiate ([doc 18 §6](18-webhook-reindex.md)).
