# 6. Pipeline Design

This document specifies the ingestion pipeline, the AST chunking strategies, the embedding strategy, the negative-retrieval (gap) algorithm, and the call-graph construction algorithm. All of it lives under `backend/archintel/core/` and is orchestrated by `ingestion/pipeline.py`.

---

## 6.1 Ingestion pipeline (step by step)

Driven as an async background job (`jobs/index_job.py`), reporting progress through the `RepoState` machine so `/repo-status` reflects each stage.

### Step 0 — Resolve & register
- Parse `repo_url` → `owner`, `name`. Compute `repo_id = hash(owner/name@embedding_model)`.
- Upsert a `RepoRecord` with `state=QUEUED`. If already `READY` and not `force_reindex`, short-circuit.

### Step 1 — Clone (`state=CLONING`)
- Shallow clone (`--depth` sufficient for blame/log of touched lines; deepen lazily if commit metadata needs it) at `ref`.
- Resolve `ref` → concrete `commit_sha`; pin everything to that SHA so the index is reproducible.
- Cache by `owner/name@sha` so re-indexing the same SHA is free.

### Step 2 — File discovery (`state=PARSING` begins)
- Walk the tree; honor `.gitignore`, then apply default include/exclude, then request-level `include_globs`/`exclude_globs`.
- Default excludes: `node_modules`, `dist`, `build`, `.venv`, vendored dirs, lockfiles, binaries, files > size cap.
- Classify each file → `Language` by extension; route to a chunker via `chunking/registry.py`. Unknown/`OTHER` languages are skipped for AST chunking (optionally whole-file doc-chunked).
- Emit a **file manifest**: `[(path, language, size)]`.

### Step 3 — Commit metadata (`commits.py`)
- For each kept file, get per-line last-commit info (`git log`/`blame`) → enables per-chunk `last_modified_commit` + `last_modified_ts` (the chunk takes the most recent commit touching its line span). Cached per file+SHA.

### Step 4 — Parse + chunk (`state=CHUNKING`)
- Per file, invoke the language chunker (§6.2). Each chunker returns `list[Chunk]` with: `type, name, file, language, code, docstring, decorators, imports, signature, symbol_path, start/end lines, is_exported, is_entrypoint, raw_call_sites`.
- Detect `TEST` chunks (path/name conventions + decorators) and `DOC` chunks (`doc_chunker.py` over README/markdown).
- Compute `content_hash` and `chunk_id` for each.

### Step 5 — Call-graph construction (`state=GRAPHING`)
- Build the symbol table, extract & resolve call sites, insert edges, fill `calls_out`/`called_by`, compute `has_test`, degrees, centrality. Full algorithm in §6.4. Persist to the graph store.

### Step 6 — Embed (`state=EMBEDDING`)
- For each chunk, build embedding text (§6.3) and batch through the `EmbeddingProvider`. Skip chunks whose `content_hash` is unchanged on re-index.

### Step 7 — Store
- Upsert each chunk into the per-repo ChromaDB collection (`document=code`, flattened metadata; §[2.6]/[4.8]). Idempotent on `chunk_id`.

### Step 8 — Gap detection (`state=DETECTING_GAPS`)
- Run all `GapDetector`s over the assembled index (chunks + graph). Score, rank, persist to the gap store (§6.5).

### Step 9 — Finalize (`state=READY`)
- Update `RepoRecord` counts (`chunk_count`, `edge_count`, `gap_count`, `languages`, `indexed_at`). Mark `READY`.

**Re-index path:** Steps 1–4 produce fresh chunks; a `content_hash` diff against the registry yields *added/changed/removed* chunk sets. Only changed chunks are re-embedded and upserted; removed chunk ids are deleted from Chroma + graph; the graph and gaps are recomputed for affected neighborhoods (or fully, early on, for simplicity).

---

## 6.2 AST chunking strategy

**Principle:** one chunk = one *semantically complete* unit (function, method, class, or a module-level block), never a fixed-size window. Boundaries come from the syntax tree, so a function is never split mid-body. Oversized units have a fallback (below).

### 6.2.1 Python — stdlib `ast`

1. `ast.parse(source)` → module tree. Use `ast.get_source_segment` (or line spans) for exact `code`.
2. Walk top-level nodes:
   - `FunctionDef` / `AsyncFunctionDef` at module level → `FUNCTION` chunk.
   - `ClassDef` → `CLASS` chunk (class header + class-level docstring + attribute assignments). Each method inside → its own `METHOD` chunk with `parent_symbol` = the class.
   - Module-level statements (imports, constants, top-level executable code) → a single `MODULE` chunk per file (the "module preamble").
3. Per chunk extract:
   - `docstring` via `ast.get_docstring`.
   - `decorators` from `node.decorator_list` (rendered back to source).
   - `signature` from `node.args` + return annotation.
   - `imports`: module-level imports (visible to all chunks in the file) collected once and attached.
   - `is_exported`: not `_`-prefixed, or present in `__all__`.
   - `is_entrypoint`: `if __name__ == "__main__"`, framework route decorators (`@app.get/post`, `@router.*`), Click/Typer commands.
   - `raw_call_sites`: collect `ast.Call` nodes (record the called name / attribute chain) — input to the resolver.
   - `TEST` detection: file under `tests/` or matching `test_*.py`/`*_test.py`, or function name `test_*`, or `@pytest`/`unittest.TestCase` method.
4. **Oversize fallback:** a function longer than the chunk-size cap is kept whole if under a hard cap; beyond the hard cap it is split at statement boundaries into ordered sub-chunks (`name#part1`, `#part2`) that share `symbol_path` so the graph treats them as one node.

### 6.2.2 JS / TS / JSX / TSX — `tree-sitter`

Use `tree-sitter` grammars (`tree-sitter-javascript`, `tree-sitter-typescript` incl. TSX). Query the parse tree with S-expression queries:

1. Load grammar by extension; `.tsx`/`.jsx` use the JSX-enabled grammar.
2. Capture declarations via tree-sitter queries:
   - `function_declaration`, `generator_function_declaration` → `FUNCTION`.
   - `class_declaration` → `CLASS`; `method_definition` inside → `METHOD`.
   - Arrow functions / function expressions bound to a name (`const x = () => …`, `export const handler = …`) → `FUNCTION` (name from the binding).
   - `interface_declaration` / `type_alias_declaration` (TS) → captured as `CLASS`-like declaration chunks (useful for contract-drift detection).
   - Top-level imports/exports + module statements → a `MODULE` chunk.
3. Per chunk extract:
   - `docstring`: leading block comment / JSDoc (`/** … */`) immediately preceding the node.
   - `decorators`: TS decorators (`@Component`, `@Injectable`) where present.
   - `signature`: parameters + return type annotation (TS).
   - `imports`: `import …` statements at module top.
   - `is_exported`: presence of an `export` modifier / `export {…}` / default export.
   - `is_entrypoint`: a registered route handler, `main`, or a known framework entry; conservative.
   - `raw_call_sites`: `call_expression` + `new_expression` callee names.
   - `TEST` detection: `*.test.ts`/`*.spec.ts`, `__tests__/`, or `describe(`/`it(`/`test(` call wrappers.
4. **Oversize fallback:** same statement-boundary split as Python.

### 6.2.3 Common output contract
Every chunker returns canonical `Chunk` objects (minus the graph-derived fields `calls_out`/`called_by`/`has_test`, which the graph pass fills). Adding a new language = implementing one `Chunker` and registering it; nothing else changes.

---

## 6.3 Embedding strategy

### What we embed (`build_embedding_text`)
We embed a **composed representation**, not raw code alone, so retrieval matches on intent and identity, not just tokens:

```
[type] [language] symbol_path
signature
docstring (if any)
---
code (truncated to token budget, head+tail if oversized)
```

Rationale: prepending `symbol_path`, `signature`, and `docstring` boosts recall for natural-language queries ("how does routing work") while the code body anchors specificity. For very large chunks we keep the head and tail (declarations + return) rather than a middle slice.

### Model & dimension
- Embedding model is chosen via config (`EmbeddingProvider`); its `dimension` is recorded per collection and stamped on each chunk (`embedding_model`). A collection never mixes models — changing the embedder ⇒ new `repo_id` ⇒ new collection.
- Default leans to a strong hosted code-aware embedder; **local fallback** is a sentence-transformer for offline/SynapseOS deployments (selected automatically when no hosted key + local mode).

### Batching & idempotency
- Embed in batches up to `EmbeddingProvider.max_batch`; backoff on rate limits.
- Re-index skips unchanged `content_hash`, so embedding cost scales with the diff, not repo size.

### Query embedding
- The user query is embedded with the **same** model as the collection. Optional light query expansion (append detected symbol mentions) before search.

---

## 6.4 Call-graph construction

Goal: a directed multigraph of intra-repo call/instantiate/inherit edges, with confidence, plus retained external edges. Best-effort static resolution (no full type inference early on).

### Phase A — Symbol table
For each module build a map of names defined/visible there:
- Defined symbols: every chunk's `symbol_path` and its short name, scoped to module (and class for methods).
- Imported names: parse `imports` to map local alias → source module/symbol (`from a.b import c as d` ⇒ `d → a.b.c`; `import x.y` ⇒ `x.y` namespace).
- Result: `{ (module, local_name) -> candidate symbol_path(s) }`.

### Phase B — Call-site extraction
From each chunk's `raw_call_sites` (Python `ast.Call`; JS/TS `call_expression`/`new_expression`):
- Record the **callee shape**: bare name (`foo`), attribute chain (`obj.method`, `mod.func`), or constructor (`new Cls`).
- Tag the kind: `CALL`, `INSTANTIATE` (constructors), and separately collect `INHERIT` from class bases / `extends`.

### Phase C — Resolution (`resolver.py`)
For each call site, resolve to a defined chunk in priority order:
1. **Local scope** — same module / same class (`self.method`, sibling functions).
2. **Imported symbol** — via the symbol table's alias map → target module's symbol.
3. **Qualified name** — `pkg.mod.func` matched against known `symbol_path`s.
4. **Heuristic name match** — unique global match of the short name across the repo (lower confidence).
- Assign `confidence`: exact local/import = high (~0.9–1.0); unique-name heuristic = medium (~0.6); ambiguous = pick best + low confidence or mark external.
- Unresolved (stdlib/3rd-party) → kept as an `external=True` edge target string in `Chunk.external_calls` (not a node), so error-handling heuristics can still see "this calls `requests.get`".

### Phase D — Edge insertion & derived fields
- Insert resolved edges into the graph store (`edges` table) and append callee `chunk_id` to caller's `calls_out`.
- Second pass fills `called_by` (reverse edges) on every node.
- Derive:
  - `has_test` = any `called_by` chunk is `TEST` (or name-convention link `test_foo → foo`).
  - `in_degree`/`out_degree`; `centrality` = degree (Phase 3), upgradeable to PageRank (later).
- Module-level graph = collapse symbol nodes to their `module`/file; edge `weight` = count of underlying symbol edges.

### Determinism & cycles
- Resolution is order-independent (symbol table built fully before resolving). Cycles are allowed (recursion/mutual calls); traversal guards with a visited set.

---

## 6.5 Negative retrieval (gap) algorithm

Each detector implements `GapDetector.detect(index) -> list[Gap]` where `index` exposes chunks + graph + commit metadata. `runner.py` runs them, `scorer.py` ranks. (Families & types per [Architecture §2.3](02-architecture.md#23-negative-retrieval-layer-gap-detection) / [Data Models §4.1](04-data-models.md#41-enums).)

### Coverage detectors
```
UNTESTED:    for chunk in chunks where chunk.is_exported and chunk.type in {FUNCTION,METHOD}:
                 if not chunk.has_test: emit(UNTESTED, impact=norm(in_degree), confidence=0.9)
UNDOCUMENTED: for chunk where is_exported and type in {FUNCTION,METHOD,CLASS}:
                 if not chunk.docstring or trivial(docstring): emit(UNDOCUMENTED, confidence=0.85)
ORPHAN:      for chunk where called_by == [] and not (is_entrypoint or is_exported or type==TEST):
                 emit(ORPHAN, confidence=0.6)   # possible dead code (heuristic)
NO_ERROR_HANDLING: for chunk where external_calls intersect IO_PATTERNS and no try/except in code:
                 emit(NO_ERROR_HANDLING, confidence=0.5)
```

### Consistency detectors
```
DOCSTRING_DRIFT: parse documented params/returns from docstring; diff against chunk.signature.
                 mismatch in names/arity, or documents a return the code never returns → emit (conf 0.7)
DOC_CODE_DRIFT:  extract symbol/identifier references from DOC chunks; for each, check it still exists
                 in the symbol table. missing → emit (conf 0.6, related_chunk = the doc)
TEST_CODE_DRIFT: for TEST chunk referencing symbol S, if S's current signature differs from how the
                 test calls it (arity) → emit (conf 0.5)
CONTRACT_DRIFT:  for an interface/abstract method, compare signatures of its implementations;
                 divergence → emit (conf 0.6)
```

### Staleness detectors (need commit timestamps)
```
STALE_DOC:          DOC chunk.last_modified_ts < max(ts of code symbols it references) - threshold
STALE_NEIGHBORHOOD: chunk unchanged for > T while its graph neighbors' median churn is recent
                    → recency_factor scales with the age delta
STALE_TEST:         TEST chunk.last_modified_ts << code-under-test.last_modified_ts
```

### Scoring (`scorer.py`)
```
score = clamp(0,1,  w_type·type_weight + w_impact·impact
                  + w_recency·recency_factor + w_conf·confidence)
severity = bucket(score, is_exported, family)   # exported + high impact pushes toward HIGH/CRITICAL
```
- `impact` = normalized call-graph centrality of `primary_chunk_id` (a gap on a hub matters more).
- `recency_factor` ∈ [0,1] from commit-age delta (0 for non-staleness gaps).
- Weights configurable per family; score components are stored on the `Gap` for transparency/tuning.
- Dedup: gaps keyed by `(type, primary_chunk_id, detector_version)`; re-index updates in place.

### Use at query time
When a chat query is **gap-shaped** (intent classifier in `reasoning/intent.py`, or embedding/keyword match against gap topics like "untested", "missing", "outdated"), top relevant gaps for the implicated chunks are injected into context with `via="gap"` and reported in `gaps_referenced`.

### Evaluation
`scripts/eval_gaps.py` runs detectors against fixture repos with known-seeded gaps to track precision/recall per detector as weights and heuristics evolve.
