# 13. Multi-Repo Support

> Extends the single-repo architecture in [Architecture §2.1](02-architecture.md#21-system-components) / [§2.6](02-architecture.md#26-chromadb-collection-schema) and the API in [API Design §5](05-api-design.md). **Phase 10** — designed to layer on without breaking single-repo (§13.6).

---

## 13.1 Use cases

ArchIntel's single-repo model answers questions about one codebase. Real systems are fleets of repos — microservices, a library + its consumers, an org's whole estate. Multi-repo support targets four classes of question that are *impossible* against a single index:

| Use case | Example question | Needs |
|---|---|---|
| **Cross-service call tracing** | "How does `checkout-service` call `payments-service`?" | cross-repo call graph (§13.4) |
| **Reverse dependency / impact** | "Which of my repos depend on `auth-lib` ≥ 2.0?" | cross-repo import edges + version metadata |
| **Consistency across services** | "What's inconsistent in how these three services handle auth?" | cross-repo gap aggregation + comparison (§13.3, §13.5) |
| **Org-wide architecture** | "Show the dependency graph across my entire org." | cross-repo graph export with repo boundaries (§13.4) |

The unit of multi-repo work is the **`RepoGroup`** — a named, user-owned set of repos indexed and queried together.

---

## 13.2 Architecture changes needed

Multi-repo touches the three storage layers and adds one data model. The guiding constraint: **a `RepoGroup` is an overlay over independent single-repo indexes, never a merged index.** Each repo keeps its own ChromaDB collection, graph subtree, and gap set; the group adds cross-repo edges and fan-out query logic on top.

### 13.2.1 ChromaDB — multi-collection query

Single-repo uses one collection per repo (`repo_{repo_id}`, [§2.6](02-architecture.md#26-chromadb-collection-schema)). A group query must search **N collections** and merge results. We do **not** merge collections (that would break per-repo isolation, re-index, and deletion). Instead:

```
group_search(group, query_vec, top_k):
    # fan out: query each member collection in parallel
    per_repo = parallel_map(group.repos, lambda r:
                   chroma.collection(r.repo_id).query(query_vec, n_results=top_k))
    # merge: normalize scores, tag provenance, take global top_k
    merged = []
    for repo_id, hits in per_repo:
        for h in hits:
            h.repo_id = repo_id
            merged.append(h)
    return rerank(merged, query_vec)[:top_k]    # §13.3 ranking
```

**Embedding-model constraint:** all repos in a group **must share the same `embedding_model`** — vectors are only comparable within one embedder ([doc 12 §12.6](12-reindex-strategy.md#126-re-index-triggers)). Adding a repo indexed under a different embedder to a group is rejected at the API (§13.5); the group records its `embedding_model` and enforces it.

Parallel fan-out keeps latency ≈ a single-collection query (collections are queried concurrently), at the cost of N× the vector work — acceptable for group sizes in the tens; for very large groups a two-stage coarse-to-fine (query a per-repo centroid first, then only promising repos) is a later optimization.

### 13.2.2 Graph store — cross-repo edges

The graph store ([§2.6](02-architecture.md#26-chromadb-collection-schema), [§6.4](06-pipeline-design.md#64-call-graph-construction)) already holds intra-repo `edges(source_id, target_id, …)`. Cross-repo edges are a new, separately-tracked kind:

```
cross_repo_edges(
  id, group_id,
  source_repo_id, source_chunk_id,
  target_repo_id, target_chunk_id,         # target_chunk_id may be NULL (unresolved endpoint)
  target_descriptor TEXT,                  # e.g. "POST /v1/charges", "payments.proto:Charge", "auth-lib@2.1"
  kind,                                    # http_call | grpc | import_dep | event_topic | shared_symbol
  confidence,                              # LOW by default — see §13.4
  evidence_json,                           # call site, URL string, proto path, import stmt
  detected_at
)
```

Kept in a **separate table keyed by `group_id`**, not interleaved with intra-repo edges, because (a) they have fundamentally lower confidence, (b) they exist only in a group context, and (c) deleting a group must not touch any repo's own graph. Intra-repo traversal is unchanged; group traversal unions intra-repo edges of all members with the group's cross-repo edges.

### 13.2.3 Symbol namespace — disambiguation

The same symbol name (`utils.parse`, `Config`, `handler`) exists in many repos. Single-repo `symbol_path` (`pkg.module.Class.method`) is unique only *within* a repo. For groups we use a **fully-qualified group symbol path**:

```
group_symbol_path = "{repo_id}::{symbol_path}"
# e.g. "checkout-svc::app.api.checkout.create_order"
```

Resolution and citations within a group always carry the `repo_id` prefix; the resolver ([§6.4 Phase C](06-pipeline-design.md#64-call-graph-construction)) never resolves a call site across repo boundaries by name alone (that would produce false edges — two services with a `validate()` are unrelated). Cross-repo edges are only created by the dedicated detectors in §13.4, never by name-matching.

### 13.2.4 New data model — `RepoGroup`

```python
class RepoGroup(BaseModel):
    group_id: str                      # hash(owner + name)
    name: str
    owner: str                         # user/org that owns the group (security: doc 14)
    repo_ids: list[str] = []           # members; all share embedding_model
    embedding_model: str               # enforced across all members
    cross_repo_edge_count: int = 0
    created_at: int
    updated_at: int
    cross_repo_detectors: list[str] = ["http_call", "import_dep", "grpc", "event_topic"]
```

Stored in a new `repo_groups` SQLite table plus a `repo_group_members(group_id, repo_id)` join table. A repo may belong to multiple groups.

---

## 13.3 Cross-repo retrieval

When `/chat` ([API §5.3](05-api-design.md#53-post-chat)) receives a `repo_group_id` instead of a `repo_id`:

1. **Fan-out vector search** across member collections (§13.2.1), each returning its local top-k with similarities.
2. **Merge & re-rank.** Scores from different collections are comparable (same embedder, same metric), so they can be pooled directly — but we apply a small **provenance-aware re-rank** so one chatty repo can't dominate the context:

```
group_rank(hit) = hit.similarity
                - REPO_DOMINANCE_PENALTY * (hits_already_taken_from(hit.repo_id))
```

This is a round-robin-ish diversity nudge (default `REPO_DOMINANCE_PENALTY = 0.02`): it gently spreads context across repos so a question about three services doesn't return 12 chunks from one. Pure top-similarity is used when the query clearly targets one repo (intent mentions a service name → that repo's penalty is waived).

3. **Cross-repo graph expansion.** Seeds expand along *both* intra-repo edges (within each seed's repo) and cross-repo edges of the group (§13.4) — so a seed in `checkout-svc` can pull in the `payments-svc` handler it calls.
4. **Group gap injection.** Gaps are fetched from all member gap stores, filtered/ranked as in [doc 09 §9.2.3](09-negative-retrieval-deep-dive.md#923-ranking-gaps-against-retrieved-chunks), with the `repo_id` carried through.

### 13.3.1 Citations show provenance

Every `Citation` ([Data Models §4.6](04-data-models.md#46-chat-models)) in a group answer gains a `repo_id` + `repo_name` field, and the UI prefixes each citation with the repo:

```
[checkout-svc] app/api/checkout.py:88-140  create_order        (via=vector, 0.81)
[payments-svc] app/handlers/charge.py:12-60 ChargeHandler.post  (via=graph, cross-repo)
```

The answer is instructed to attribute claims to the originating service ("`checkout-svc` calls `payments-svc`'s `/v1/charges` endpoint via …"), which is the whole point of a cross-service question.

---

## 13.4 Cross-repo call graph

Intra-repo edges are resolved statically with high confidence ([§6.4](06-pipeline-design.md#64-call-graph-construction)). **Cross-repo calls cannot be resolved the same way** — a service calling another over HTTP has no static link a parser can follow. We detect them via **kind-specific heuristic detectors**, all emitting **low-confidence** edges that are clearly marked as such.

### 13.4.1 Detected edge kinds

| Kind | Signal | Resolution target | Confidence |
|---|---|---|---|
| **http_call** | HTTP client call (`requests.post`, `httpx`, `fetch`, axios) with a URL/path string literal | match the path against another member's route decorators (`@app.post("/v1/charges")`) | LOW–MEDIUM (high only on exact route-string match) |
| **grpc** | generated stub usage (`PaymentsStub.Charge`) or `.proto` import | match service/method against the other repo's proto definitions / generated servicers | MEDIUM (proto names are explicit) |
| **import_dep** | a member imports a package that *is* another member (by package name / monorepo path) | link to that member as a whole, optionally to the exported symbol | MEDIUM–HIGH (imports are explicit) |
| **event_topic** | publish/subscribe to a named topic/queue (`kafka.produce("orders.created")`, `emit("orders.created")`) | match producers to consumers of the same topic string | LOW (topic strings are loose) |
| **shared_symbol** | identical exported symbol from a shared lib used by multiple members | link consumers to the lib's definition | MEDIUM |

### 13.4.2 Why low confidence, and how it's surfaced

We **cannot** prove an HTTP call reaches a specific handler — the URL may be built dynamically, routed by a gateway, or versioned. So:

- Every cross-repo edge carries `confidence` and the `evidence_json` (the literal URL/topic/import that triggered it).
- Traversal and visualization render cross-repo edges distinctly from intra-repo edges (dashed/colored, with a confidence tier — same treatment as heuristic intra-repo edges in [Architecture §2.4](02-architecture.md#24-call-graph-traversal-design) and [API §5.6](05-api-design.md#56-get-repo-graphrepo_id)).
- Answers hedge accordingly: *"`checkout-svc` appears to call `payments-svc`'s `POST /v1/charges` (matched by URL string; not statically verified)."*
- Unresolved endpoints (an HTTP call to a path no member exposes) are kept as edges with `target_chunk_id = NULL` and `target_descriptor` set — useful for "calls an external/unknown service" analysis, never dropped.

### 13.4.3 Construction timing

Cross-repo edges are (re)computed **at group level**, triggered when: a repo is added/removed from a group, or any member is re-indexed ([doc 12](12-reindex-strategy.md)). The detector runs over the already-indexed members' chunks (it needs each member's route table, proto definitions, imports, and call sites — all present post-index), so it's a fast overlay pass, not a re-index. Results are stored in `cross_repo_edges` keyed by `group_id`.

### 13.4.4 Visualization — repos as containers

Group graph export ([§13.5](#135-repo-group-api-extensions)) returns a `GraphSlice` ([Data Models §4.4](04-data-models.md#44-graph-models)) extended with repo grouping: each node carries its `repo_id`, and the renderer ([Phase 4](07-phase-plan.md#phase-4), [doc 19](19-nl-graph-queries.md)) draws **repo boundaries as containers** (compound/parent nodes in Cytoscape), with cross-repo edges crossing container borders. Default level is `module` collapsed *within* each repo container, so an org-wide view shows services-as-boxes with dependency arrows between them — the "org architecture" use case.

---

## 13.5 Repo Group API extensions

All under `/api/v1`, following the conventions and error envelope of [API §5.1](05-api-design.md#51-conventions). Group operations are owner-scoped ([doc 14 §14.3](14-security.md#143-multi-user-data-isolation)).

### `POST /repo-groups`
Create a named group.
```jsonc
// request
{ "name": "payments-platform", "embedding_model": "voyage-code-3",
  "repo_ids": ["checkout-svc-id", "payments-svc-id"] }   // optional initial members
// response 201
{ "group_id": "g_4a1b", "name": "payments-platform", "embedding_model": "voyage-code-3",
  "repo_ids": ["checkout-svc-id","payments-svc-id"], "cross_repo_edge_count": 0 }
```
Rejects (`422`) any member whose `embedding_model` differs from the group's.

### `POST /repo-groups/{group_id}/repos`
Add a repo to a group (must already be indexed; must match the group's embedding model).
```jsonc
{ "repo_id": "ledger-svc-id" }
// → 200; triggers async cross-repo edge recomputation; returns updated RepoGroup
```
`DELETE /repo-groups/{group_id}/repos/{repo_id}` removes a member and recomputes cross-repo edges (the member's own index is untouched).

### `POST /chat` with `repo_group_id`
The chat request ([§5.3](05-api-design.md#53-post-chat)) accepts `repo_group_id` **instead of** `repo_id` (exactly one required). Same streaming response shape; citations carry `repo_id`/`repo_name` (§13.3.1).
```jsonc
{ "repo_group_id": "g_4a1b",
  "message": "How does checkout call the payments service?",
  "expand_hops": 1, "include_gaps": true, "stream": true }
```

### `GET /repo-groups/{group_id}/graph`
Cross-repo graph export. Params extend [§5.6](05-api-design.md#56-get-repo-graphrepo_id): `level` (`module` default), `focus` (a `group_symbol_path`), `depth`, `include_external`, `include_cross_repo` (default `true`), `max_nodes`. Returns a `GraphSlice` with per-node `repo_id` and cross-repo edges flagged.

### `GET /repo-groups/{group_id}/gaps`
Gaps across all members, with a **per-repo breakdown** and **cross-service consistency findings** (e.g. "auth handled 3 different ways across 3 services" — a group-level consistency gap computed by comparing members' auth chunks). Params: `family`, `type`, `severity`, `repo_id` (filter to one member), `cross_repo_only` (only group-level findings), plus paging. Response envelope mirrors [§5.5](05-api-design.md#55-get-repo-gapsrepo_id) with an added `counts_by_repo` map.

### `GET /repo-groups` / `GET /repo-groups/{group_id}` / `DELETE /repo-groups/{group_id}`
List, fetch, and delete groups. Deleting a group removes the group + its `cross_repo_edges` only — **never** the member repos' indexes.

---

## 13.6 Phase placement & non-breaking design

**Phase 10**, after [Phase 8 (SynapseOS)](07-phase-plan.md#phase-8) and alongside [doc 19 NL graph queries](19-nl-graph-queries.md). It is deliberately the last major capability because it builds on a *stable* single-repo core (chunking, graph, gaps, re-index all mature).

**Minimal changes to support it without breaking single-repo:**

| Area | Single-repo today | Multi-repo addition | Breaking? |
|---|---|---|---|
| ChromaDB | one collection per repo | fan-out query *over* existing collections | No — collections unchanged |
| Graph store | `edges` table | new `cross_repo_edges` table | No — additive table |
| Symbol paths | `symbol_path` | `repo_id::symbol_path` only in group context | No — single-repo paths unchanged |
| Data models | `RepoRecord` | new `RepoGroup` + join table | No — additive |
| `/chat` | requires `repo_id` | accepts `repo_id` **xor** `repo_group_id` | No — `repo_id` still works |
| Graph/gap endpoints | `/repo-*/{repo_id}` | parallel `/repo-groups/{group_id}/*` | No — new routes |
| Citations | no `repo_id` field | optional `repo_id`/`repo_name` (populated only in group answers) | No — optional fields |

The invariant that makes this clean: **a group is an overlay, not a merge.** Every member repo remains a fully-functional standalone index; the group adds fan-out retrieval, a cross-repo edge table, and parallel group-scoped endpoints. Removing multi-repo support would mean dropping the overlay — the single-repo system underneath is untouched. This mirrors the layering rule ([Folder Structure](03-folder-structure.md)): groups live in a `core/groups/` module that depends on `core`, never the reverse.
