# 21. Chunking Quality Metrics

> Instruments the chunking ([Pipeline §6.2](06-pipeline-design.md#62-ast-chunking-strategy)) and call-graph ([§6.4](06-pipeline-design.md#64-call-graph-construction)) stages, surfaces results in `RepoStatus` ([Data Models §4.5](04-data-models.md#45-repo--index-models)), and feeds the [Eval Framework (doc 11)](11-eval-framework.md). Available from [Phase 1](07-phase-plan.md#phase-1) (chunking metrics) / [Phase 3](07-phase-plan.md#phase-3) (graph metrics).

---

## 21.1 Why chunking quality matters

Retrieval quality is **downstream** of chunk quality. If the chunker mis-bounds functions, drops docstrings, or the resolver fails to connect calls, then no amount of embedding or prompt tuning recovers it — bad chunks = bad retrieval = bad answers ([doc 11 §11.1](11-eval-framework.md#111-why-eval-exists)). And you cannot tune the chunker/resolver without **measuring** what they produced on a given codebase.

These metrics are emitted by the ingestion pipeline itself and surfaced in `/repo-status` ([API §5.4](05-api-design.md#54-get-repo-statusrepo_id)) so they're **visible without reading logs** — a user (or operator) can see at a glance whether ArchIntel actually understood this codebase, and a low metric explains a disappointing retrieval result before anyone blames the LLM.

They complement the [Eval Framework (doc 11)](11-eval-framework.md): eval measures *outcome* quality (did retrieval/answers work) against golden data; these measure *intrinsic* pipeline quality (did chunking/resolution work) on **every** repo, with no golden data required. A low `call_resolution_rate` here predicts low retrieval recall there (§21.6).

---

## 21.2 Metrics definition

Computed per repo per index. All are cheap aggregates over the chunk set and graph.

| Metric | Definition | Healthy range |
|---|---|---|
| **chunk_size_distribution** | histogram of token counts per chunk: `p10, p50, p90, p99, max` | p50 ~80–300 tok; p99 below oversize cap |
| **oversize_rate** | fraction of chunks that hit the oversize fallback ([§6.2 oversize](06-pipeline-design.md#62-ast-chunking-strategy)) | < 5% |
| **call_resolution_rate** | resolved intra-repo call sites / total `raw_call_sites` (resolved vs left external, [§6.4 Phase C](06-pipeline-design.md#64-call-graph-construction)) | > 40% (varies by codebase) |
| **docstring_coverage_rate** | exported functions with a non-trivial docstring / total exported functions | informational (repo-dependent) |
| **test_detection_rate** | files under test paths that produced ≥1 `TEST`-typed chunk / total test-path files | > 90% (low = TEST detection failing, [§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) |
| **orphan_rate** | chunks with empty `called_by` and not entrypoint/exported / total chunks | < 30% (high = resolver failure or dead repo) |
| **avg_calls_out** | mean out-degree of the call graph | not near 0 |
| **avg_called_by** | mean in-degree of the call graph | not near 0 |

### 21.2.1 The degree sanity-check
`avg_calls_out` / `avg_called_by` are a **two-sided resolver sanity check**:
- **Very low** (≈0): the resolver is failing — chunks appear to call nothing/be called by nothing (likely import patterns it doesn't understand, §21.5).
- **Implausibly high**: the resolver is **over-resolving** — name-matching too aggressively ([§6.4 Phase C heuristic match](06-pipeline-design.md#64-call-graph-construction)), creating false edges (every `parse()` linked to every other `parse()`). Both extremes degrade graph-expanded retrieval and gap accuracy ([doc 11 §11.5.4](11-eval-framework.md#1154-false-positive-categories--reduction)).

`docstring_coverage_rate` here is the *same quantity* the health score's `doc_coverage_score` ([doc 17 §17.2](17-repo-health-score.md#172-score-formula)) reports to the user — computed once, used both as a pipeline metric and a health input.

---

## 21.3 How metrics are computed

- **Chunking metrics** (`chunk_size_distribution`, `oversize_rate`, `docstring_coverage_rate`, `test_detection_rate`) are computed at the **end of the CHUNKING phase** ([§6.1 step 4](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) — all inputs (`code`, `docstring`, `type`, oversize flags) exist by then.
- **Graph metrics** (`call_resolution_rate`, `orphan_rate`, `avg_calls_out/called_by`) are computed at the **end of the GRAPHING phase** ([§6.1 step 5](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) — they need resolved edges.
- Stored in the repo registry as a JSON column:
  ```sql
  -- added to repos(...) (Data Models §4.5 / §4.8)
  chunk_quality_metrics JSON   -- { chunk_size_distribution:{p10,p50,p90,p99,max},
                               --   oversize_rate, call_resolution_rate,
                               --   docstring_coverage_rate, test_detection_rate,
                               --   orphan_rate, avg_calls_out, avg_called_by,
                               --   warnings:[...], computed_at, commit_sha }
  ```
- Exposed in the `RepoStatus` response:
  ```python
  class RepoStatus(BaseModel):
      # ... existing + reindex fields (doc 12 §12.7) ...
      chunk_quality_metrics: ChunkQualityMetrics | None = None
      quality_warnings: list[str] = []     # human-readable warnings (§21.4)
  ```

Because they're stored per index with `commit_sha`, metric **trends across re-indexes** ([doc 12](12-reindex-strategy.md)) are trackable (§21.6.1).

---

## 21.4 Thresholds and warnings

When a metric crosses a warning threshold, a human-readable warning is attached to `quality_warnings` and shown on the index-progress UI ([Phase 2](07-phase-plan.md#phase-2)) and in `/repo-status`:

| Metric | Warning threshold | Warning message |
|---|---|---|
| `oversize_rate` | **> 5%** | "Many chunks are oversized — the chunker is struggling with this codebase (very long functions, generated, or minified code). Retrieval precision may be reduced." |
| `call_resolution_rate` | **< 40%** | "Low call-resolution rate — the resolver may not understand this codebase's import patterns (dynamic/star imports, unconventional structure). Graph-based features will be weaker." |
| `orphan_rate` | **> 30%** | "High orphan rate — possible resolver failure or a genuinely dead-heavy codebase. Dead-code gaps may be unreliable here." |
| `test_detection_rate` | **< 70%** (when test paths exist) | "Tests were found in the tree but few produced test chunks — test-coverage signals may be inaccurate." |
| `avg_calls_out`/`avg_called_by` | ≈ 0, or > implausible cap | "Call graph degree is abnormal — resolver may be under- or over-resolving." |

Warnings are **advisory, not failures** — ArchIntel still indexes and answers; the warnings calibrate trust. They explain *why* a result might be weak ("graph features will be weaker on this repo") so the user isn't surprised, and they tell the operator which lever to pull (§21.5).

---

## 21.5 Using metrics for tuning

### 21.5.1 Diagnosing low `call_resolution_rate`
Common causes and responses:
- **Dynamic imports** (`importlib`, runtime `require`) — statically unresolvable; expected lower rate; not a bug.
- **Star imports** (`from x import *`) — the symbol table ([§6.4 Phase A](06-pipeline-design.md#64-call-graph-construction)) can't bind names precisely → improve star-import handling (pull the module's `__all__`).
- **Unconventional module structure** (re-export hubs, deep namespace packages) — extend alias resolution.
- **Monorepo path aliases** (TS `paths` in tsconfig, `@/`-style imports) — teach the resolver the alias map.
A persistently low rate on a class of repos is a resolver backlog item; per-repo, it's a trust calibration.

### 21.5.2 Diagnosing high `oversize_rate`
- **Generated code** (protobuf, ORM models) — should be excluded ([§6.1 step 2](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)); high oversize often means generated files slipped the excludes → tighten discovery globs.
- **Very long functions** — genuine; the oversize fallback ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) handles them, but a high rate may justify raising the oversize threshold for that codebase.
- **Minified files** (a `.min.js` that escaped excludes) — exclude them.

### 21.5.3 Tuning the oversize threshold via `chunk_size_distribution`
The `p90/p99/max` of the size histogram directly inform the oversize cap: if `p99` sits just under the cap and `max` is far above, a few pathological chunks dominate — the fallback is doing its job. If `p90` is near the cap, the cap is too low for this codebase's typical function size and is over-splitting (hurting retrieval coherence) — raise it. This is the concrete feedback loop for setting `CHUNK_OVERSIZE_TOKENS`.

---

## 21.6 Metrics in the eval framework

Chunking metrics are the **bridge between intrinsic pipeline quality and outcome eval** ([doc 11](11-eval-framework.md)):

- `eval_retrieval.py` ([doc 11 §11.3](11-eval-framework.md#113-retrieval-quality-metrics)) records the repo's `call_resolution_rate` alongside its retrieval scores. The expected correlation: **low resolution rate → lower graph-expanded recall** ([doc 11 §11.3.2](11-eval-framework.md#1132-three-retrieval-configurations-measured-separately)). When a fixture's retrieval recall drops, checking its resolution rate first tells you whether the regression is in retrieval logic or upstream in chunking/resolution — preventing misdiagnosis.
- A fixture repo with a **known-low** resolution rate (e.g. a heavy-dynamic-import codebase) sets *realistic* expectations in the golden baselines ([doc 11 §11.6](11-eval-framework.md#116-regression-tracking)) — its graph-expanded recall gate is set lower because the ceiling is genuinely lower, not because the system regressed.

### 21.6.1 Tracking metric trends across re-indexes
Because metrics are stored per index with `commit_sha` (§21.3), the same repo's metrics over time reveal drift: a `call_resolution_rate` that **drops** after a refactor signals the refactor introduced patterns the resolver doesn't handle (new dynamic dispatch, a re-export layer) — surfaced the same way as health-score trends ([doc 17 §17.3](17-repo-health-score.md#173-score-history)). The cross-cutting tracker item *"Chunking quality metrics computed and stored after every index"* ([doc 10](10-phase-tracker.md)) ensures this history is always populated.

This closes the measurement loop: [doc 11](11-eval-framework.md) measures whether answers are good on curated questions; **this doc measures whether the foundation those answers stand on is sound on every repo**, and the two are explicitly cross-referenced so a regression can be traced to the right stage.
