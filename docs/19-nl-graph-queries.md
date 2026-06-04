# 19. Natural Language Graph Queries

> Enhances the structured graph endpoint in [API Design §5.6](05-api-design.md#56-get-repo-graphrepo_id), the call-graph traversal in [Architecture §2.4](02-architecture.md#24-call-graph-traversal-design), and the graph models in [Data Models §4.4](04-data-models.md#44-graph-models). **Phase 10** (after [architecture visualization, Phase 4](07-phase-plan.md#phase-4)).

---

## 19.1 Use case

`GET /repo-graph` ([§5.6](05-api-design.md#56-get-repo-graphrepo_id)) requires **structured params**: `focus` (an exact `symbol_path`), `depth`, `direction`. That's precise but unfriendly — a user must already know the symbol path. This feature adds a **natural-language → structured-graph-query** translation so users can say what they mean:

| NL query | Intended structured query |
|---|---|
| "Show me everything that touches the payment system" | focus=`payments` hub, direction=`both`, depth=2 |
| "What depends on the database connection layer?" | focus=`db` hub, direction=`in` (callers), depth=2 |
| "Show the call graph around authentication" | focus=`auth` hub, direction=`both`, depth=2 |
| "Which modules are most central to the codebase?" | centrality ranking, level=`module`, no focus |

The translation reuses the embedding index (to find the hub for a concept) and a small intent classifier (to map phrasing → graph params). The output is a normal `GraphSlice` ([§4.4](04-data-models.md#44-graph-models)) — the existing graph renderer ([Phase 4](07-phase-plan.md#phase-4)) needs no changes.

---

## 19.2 NL → graph query translation

Three steps: find the concept, classify the intent, fill the params.

### 19.2.1 Step 1 — Extract the focus concept (NL → symbol candidates)
The query names a *concept* ("the payment system"), not a symbol. We resolve concept → hub chunk via the **existing vector index**:

```
extract_focus(query, repo_id):
    # strip graph-intent words so the embedding matches the concept, not the verb
    concept = strip_intent_phrases(query)          # "what depends on the database layer" → "database layer"
    seeds = vector_search(repo_id, embed(concept), top_k=GRAPH_FOCUS_K)   # default 8
    # the focus is the highest-centrality chunk among the top seeds, not just the
    # most-similar one — "the payment system" means the payment HUB, not a leaf helper
    focus = argmax(seeds, key=lambda c: 0.6*c.similarity + 0.4*normalized_centrality(c))
    return focus, seeds, focus.similarity          # similarity → confidence (§19.4)
```

The centrality blend is the key trick: a concept query wants the *central node* for that concept (the dispatcher, the connection-pool class), not the most lexically-similar snippet. Centrality comes from the call graph ([§6.4](06-pipeline-design.md#64-call-graph-construction)). If `level=module`, the focus is collapsed to the focus chunk's module.

### 19.2.2 Step 2 — Classify graph intent → direction
A lightweight classifier (§19.3) maps the query's verb/phrasing to a traversal **direction**:

| Phrasing signal | direction |
|---|---|
| "depends on", "what calls", "who uses", "callers of", "what relies on" | `in` (callers) |
| "what does X call", "callees", "what X uses", "downstream of" | `out` (callees) |
| "everything around", "related to", "touches", "the X subsystem" | `both` |
| "most central", "most connected", "hubs" | n/a → centrality mode (no focus) |

### 19.2.3 Step 3 — Infer depth from scope words
Depth is inferred from how broad the query sounds:

| Scope words | depth |
|---|---|
| "directly calls", "immediate", "direct callers" | 1 |
| (default / unspecified) | 2 |
| "everything", "all", "entire", "whole subsystem", "deeply" | 3 (capped at `GRAPH_MAX_DEPTH`) |

```
translate(query, repo_id, level):
    intent = classify_graph_intent(query)            # §19.3
    if intent.cls == CENTRALITY or intent.cls == FULL:
        return GraphParams(focus=None, level=level,
                           mode=intent.cls, max_nodes=...)
    focus, seeds, conf = extract_focus(query, repo_id)
    return GraphParams(focus=focus.symbol_path, level=level,
                       direction=intent.direction, depth=infer_depth(query),
                       confidence=conf)
```

The resulting `GraphParams` are exactly what `/repo-graph` ([§5.6](05-api-design.md#56-get-repo-graphrepo_id)) consumes — so NL translation is a thin front-end over the existing traversal engine, not a new graph system.

---

## 19.3 Graph query intent classifier

**Separate** from the chat intent classifier ([doc 09 §9.1](09-negative-retrieval-deep-dive.md#91-intent-classification)) — that one decides factual/relational/gap-shaped for *retrieval*; this one decides *graph traversal shape*. Both follow the same keyword+embedding pattern, but the output classes differ.

### 19.3.1 Classes

| Class | Meaning | → `/repo-graph` params |
|---|---|---|
| **DEPENDENCY** | "what depends on X" | focus=X hub, `direction=in` |
| **CALLEES** | "what does X call" | focus=X hub, `direction=out` |
| **CENTRALITY** | "what is most connected/central" | no focus; rank nodes by centrality, return top-N |
| **SUBGRAPH** | "show me the X subsystem / around X" | focus=X hub, `direction=both`, depth≥2 |
| **FULL** | "show me the whole thing / architecture" | no focus, `level=module`, whole-repo graph |

### 19.3.2 Classification
```
classify_graph_intent(query):
    kw = match against GRAPH_INTENT_LEXICON          # per-class trigger phrases (§19.2.2 table)
    emb = max cosine(embed(query), class_prototype)  # small set of canonical phrasings per class
    cls = argmax over classes of combine(kw, emb)
    direction = {DEPENDENCY: "in", CALLEES: "out", SUBGRAPH: "both"}.get(cls)
    return GraphIntent(cls=cls, direction=direction, confidence=score)
```
Mirrors the chat classifier's max(keyword, embedding) approach ([doc 09 §9.1.2](09-negative-retrieval-deep-dive.md#912-signals-that-raise-gap_shaped)) so the two are consistent and share infra. CENTRALITY/FULL short-circuit focus extraction (no concept to resolve).

---

## 19.4 API extension

### `POST /graph-query`
```jsonc
// request
{
  "repo_id": "a1b2c3d4",
  "query": "what depends on the database connection layer?",
  "level": "symbol",        // symbol | module (as in /repo-graph)
  "max_nodes": 300
}
```
```jsonc
// response — a GraphSlice (Data Models §4.4) PLUS the interpretation:
{
  "repo_id": "a1b2c3d4",
  "level": "symbol",
  "focus": "app.db.pool.ConnectionPool",
  "depth": 2,
  "nodes": [ /* GraphNode[] */ ],
  "edges": [ /* GraphEdge[] */ ],
  "truncated": false,
  "stats": { "node_count": 41, "edge_count": 63 },
  "query_interpretation": {
    "intent_class": "DEPENDENCY",
    "focus_found": true,
    "focus_chunk_id": "c_5a1f...",
    "focus_symbol": "app.db.pool.ConnectionPool",
    "direction": "in",
    "depth": 2,
    "confidence": 0.74,
    "alternatives": [                       // other candidate foci if confidence is low
      { "symbol": "app.db.session.Session", "confidence": 0.61 }
    ]
  }
}
```

### 19.4.1 Low-confidence → confirm before executing
If `extract_focus` returns low similarity (below `GRAPH_FOCUS_CONFIDENCE_MIN`, default 0.45 — embedding-model-calibrated, [doc 09 §9.3.2](09-negative-retrieval-deep-dive.md#932-algorithm-sketch)), the endpoint **returns the interpretation + alternatives without executing** the full traversal (or returns a small tentative slice flagged `low_confidence`). The client then asks the user to confirm/pick a focus (§19.5). This prevents confidently rendering the wrong subsystem — the graph analogue of the embedding-hole hedge ([doc 09 §9.3.3](09-negative-retrieval-deep-dive.md#933-how-it-feeds-the-answer)). Errors otherwise follow [§5.1](05-api-design.md#51-conventions): `404`, `409 repo_not_ready`, `422` (empty query).

---

## 19.5 Web UI

On the graph view ([Phase 4](07-phase-plan.md#phase-4), `repo/[repoId]/graph`):

- **Natural-language search bar** above the graph canvas: type "what depends on auth" instead of picking a symbol from a tree.
- **Interpretation chip:** after a query, a chip shows how it was understood — *"Showing 2-hop callers of `app.db.pool.ConnectionPool`"* — with an **edit affordance** to adjust `direction`/`depth`/`focus` (which re-runs against `/repo-graph` directly with the tweaked structured params). This makes the translation transparent and correctable, never a black box.
- **Low-confidence disambiguation:** when `confidence < min`, the bar shows *"Did you mean…"* with the `alternatives` from the response; the user picks, then it executes.
- **"Explain this subgraph" button:** sends the rendered `GraphSlice` to `/chat` (reusing the chat pipeline, [doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)) for a narrative explanation grounded in exactly the visible nodes — bridging the visualization and the chat surfaces ([Phase 4 exit criteria](07-phase-plan.md#phase-4)).

This makes the architecture graph explorable by intent rather than by knowing symbol paths — the same "ask in plain language" affordance the chat already has, now for the graph.

---

## 19.6 Phase placement

**Phase 10**, after [architecture visualization (Phase 4)](07-phase-plan.md#phase-4) provides the renderer and `/repo-graph`, and alongside [multi-repo (doc 13)](13-multi-repo.md) (NL graph queries extend naturally to a `repo_group_id` → cross-repo graph, [§13.5](13-multi-repo.md#135-repo-group-api-extensions)). Dependencies:

| Depends on | For |
|---|---|
| [Call graph (Phase 3)](07-phase-plan.md#phase-3) | centrality, traversal, the graph itself |
| [Architecture visualization (Phase 4)](07-phase-plan.md#phase-4) | `/repo-graph`, the renderer, "explain subgraph" |
| [Retrieval (Phase 2)](07-phase-plan.md#phase-2) | vector search for focus extraction |

It adds **no new graph storage or traversal** — purely a translation + UI layer over Phase 4. Exit criteria added to the [phase tracker (doc 10)](10-phase-tracker.md) Phase 10 section.
