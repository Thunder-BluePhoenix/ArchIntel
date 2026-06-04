# 27. Performance Targets and Benchmarks

> Defines what "fast enough" means and how it's measured. Builds on [Tech Stack §8](08-tech-stack.md), the ingestion pipeline ([§6.1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)), [Architecture §2.1](02-architecture.md#21-system-components), and the failure/degradation modes in [doc 26](26-failure-modes.md). Targets here feed the per-phase Phase Metrics in [doc 10](10-phase-tracker.md).

---

## 1. Performance philosophy

- **Define targets before building.** Without a target you can't know when to stop optimizing — or when you've regressed. Every target below is a commitment measured by a named script against a named fixture.
- **Measure at each phase.** Benchmarks run at phase completion and write to a history (§5–6), so a regression is caught at the phase that caused it, not three phases later. This mirrors the eval baselines ([doc 11 §11.6](11-eval-framework.md#116-regression-tracking)).
- **Two profiles, optimized separately.** **Indexing** is a *throughput* problem (process many chunks; batch, parallelize, cache). **Query** is a *latency* problem (one answer, fast; cache, bound expansion, stream early). Conflating them leads to wrong optimizations — they share almost no hot path.

---

## 2. Indexing performance targets

Targets by repo size. **Methodology (all rows):** run `scripts/bench_index.py` (§5) against the named fixture, **5 runs**, report **median** total and per-stage; the run uses the hosted embedder unless noted (Ollama/local embedders are slower and measured separately). Caches cleared between runs for cold numbers (`--cold`); warm re-index numbers reported separately ([doc 12](12-reindex-strategy.md)).

### Small repo (< 1k files, < 50k lines) — fixture `sample-flaskapp`-scale (e.g. `pallets/flask`)
| Stage | Target |
|---|---|
| **Total index time** | **< 2 min** |
| clone | < 10 s |
| parse + chunk | < 20 s |
| call graph construction | < 15 s |
| embedding (hosted) | < 30 s |
| gap detection | < 15 s |

### Medium repo (1k–10k files, 50k–500k lines)
| Stage | Target |
|---|---|
| **Total index time** | **< 15 min** |
| clone | < 60 s |
| parse + chunk | < 3 min |
| call graph construction | < 4 min |
| embedding (hosted) | < 6 min |
| gap detection | < 2 min |

### Large repo (10k–50k files, 500k–5M lines)
| Stage | Target |
|---|---|
| **Total index time** | **< 90 min** |
| clone | < 5 min |
| parse + chunk | < 25 min |
| call graph construction | < 30 min |
| embedding (hosted) | < 25 min |
| gap detection | < 8 min |

**What to optimize first at large scale:** the two superlinear stages dominate — **call graph resolution** (§4: ensure short-name-indexed symbol table, not O(n·m)) and **embedding throughput** (§4: max batch size + parallel batches against the provider's rate limit). Clone and parse are I/O- and CPU-bound but linear; gap detection is cheap relative to the rest. If a large repo blows the budget, profile graphing and embedding first. (And recall the degradation valve: index-without-graph if graphing OOMs, [doc 26 §2i](26-failure-modes.md).)

---

## 3. Query performance targets

| Target | Value | What contributes | If missed, optimize |
|---|---|---|---|
| **Chat p50 (time to first token)** | **< 800 ms** | embed query + vector search + graph expand + prompt build + provider TTFT | provider TTFT (model tier/streaming), prompt size |
| **Chat p95 (TTFT)** | **< 2000 ms** | tail: provider latency, large context assembly | bound context (budget, [doc 09 §9.2.1](09-negative-retrieval-deep-dive.md#921-token-budget-allocation)); cap expansion |
| **Vector search** | **< 100 ms** | ChromaDB HNSW query on the repo collection | HNSW params (§4); collection size (§4) |
| **Call graph expansion** | **< 200 ms** | SQLite neighbor lookups, N-hop, re-rank | bidirectional indexes ([§2.6](02-architecture.md#26-chromadb-collection-schema)); lower `expand_hops` |
| **Gap injection** | **< 50 ms** | gap-store fetch + query-aware re-rank ([doc 09 §9.2.3](09-negative-retrieval-deep-dive.md#923-ranking-gaps-against-retrieved-chunks)) | indexed gap store; cap count |
| **`/repo-gaps` response** | **< 300 ms** | filtered/sorted/paged gap query | indexes on `(repo_id, family/severity)` ([§4.8](04-data-models.md#48-chromadb-metadata-what-is-stored-vs-what-is-reconstructed)) |
| **`/repo-graph` (module level)** | **< 500 ms** | collapsed graph build + serialize | precompute module collapse; node cap |
| **`/repo-graph` (symbol level)** | **< 1 s** | focused subgraph extraction + serialize | depth/`max_nodes` cap ([API §5.6](05-api-design.md#56-get-repo-graphrepo_id)) |

TTFT (not total answer time) is the headline chat metric because streaming means the user perceives responsiveness by *when tokens start*, and the prompt leads with the answer ([doc 25 §2 principle 5](25-prompt-library.md#2-prompt-design-principles)). Everything up to the first token (embed → search → expand → build) is ArchIntel's controllable budget; provider TTFT is the rest.

---

## 4. Known bottlenecks and mitigations

| Bottleneck | Why | Mitigation |
|---|---|---|
| **git blame/log** for `last_modified_commit` | per-file history walk; slow on large repos ([§6.1 step 3](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) | batch blame calls; **cache by `file+SHA`** (immutable); make commit metadata **optional** in config — its absence only degrades staleness ([doc 26 §2j](26-failure-modes.md)) |
| **tree-sitter on very large JS files** | parse time grows with file size; pathological files stall | **per-file parse timeout**; **skip oversize files** past a byte cap (excluded + logged, [doc 21 §21.5.2](21-chunking-quality-metrics.md#215-using-metrics-for-tuning)); subprocess isolation ([doc 26 §2e](26-failure-modes.md)) |
| **call graph resolution** | naive resolution is O(n·m) (n call sites × m symbols) ([§6.4](06-pipeline-design.md#64-call-graph-construction)) | **symbol table indexed by short name** → resolution is a dict lookup + scope filter, not a scan; **early exit** on unique match; build the table once before resolving |
| **ChromaDB query on large collections** | HNSW recall/latency degrade past **~1M vectors** in one collection | tune **HNSW params** (`M`, `ef_construction`, `ef_search`) for the size; **partition** very large repos (per-package sub-collections) or move to ChromaDB server mode (§7) |
| **embedding batching** | small batches waste provider throughput (per-request overhead dominates) | **max batch size per provider** (`EmbeddingProvider.max_batch`, [§6.3](06-pipeline-design.md#63-embedding-strategy)); **async parallel batches** up to the rate limit; content-hash cache skips unchanged ([doc 12 §12.3](12-reindex-strategy.md#123-diff-algorithm)) |
| **gap staleness pass** | needs commit timestamps for every chunk ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) | reuse the blame cache; **skip staleness** entirely when timestamps are absent (lowered-confidence, [doc 17 §17.2.3](17-repo-health-score.md#172-score-formula)) — never block on it |

---

## 5. Measurement scripts

| Script | Measures | Output |
|---|---|---|
| `scripts/bench_index.py` | index a fixture repo **N** times; per-stage timing | p50/p95/max per stage + total; JSON + console table |
| `scripts/bench_query.py` | run a golden dataset ([doc 11 §11.2](11-eval-framework.md#112-golden-dataset-format)) through `/chat`; TTFT + total latency | p50/p95 TTFT, p50/p95 total; per-intent breakdown |
| `scripts/bench_chroma.py` | ChromaDB query latency as collection grows (10k, 100k, 500k, 1M vectors) | latency curve vs size; flags the degradation knee (§4) |

```bash
make bench                 # runs bench_index (small fixture) + bench_query (golden subset)
python scripts/bench_index.py --repo sample-flaskapp --runs 5 --cold
python scripts/bench_query.py --dataset retrieval.jsonl
python scripts/bench_chroma.py --sizes 10000,100000,500000,1000000
```

**Storage & comparison:** like eval baselines ([doc 11 §11.6.1](11-eval-framework.md#116-regression-tracking)), each run writes `tests/fixtures/perf/baselines/<git_sha>__<ts>.json` with the phase, fixture, and numbers; `scripts/bench_dashboard.py` renders the trend across phases so a regression's onset is visible by phase. Perf baselines, like eval baselines, are only comparable within the same hardware class — the baseline records a `host_class` tag.

---

## 6. Performance regression policy

- **In CI (fast only):** `bench_query.py` on a **small** golden subset (the full `bench_index` on large repos is too slow for per-commit CI; it runs at phase completion). This keeps per-commit CI under a minute while still guarding the user-facing latency path.
- **CI failure thresholds (two-sided, like eval [doc 11 §11.6.2](11-eval-framework.md#1162-ci-integration)):**
  - **fail if chat p95 TTFT > 3000 ms** (absolute ceiling),
  - **fail if vector search > 200 ms** (absolute ceiling),
  - **fail if any metric regressed > 20% vs the current baseline** (relative).
- **Investigating a regression:** the structured per-stage timing logs ([doc 26 §7](26-failure-modes.md)) are the first stop — `bench_index`/`bench_query` emit the same `stage=… ms=…` fields, so you can see *which stage* grew. Compare the offending run's per-stage JSON to the previous baseline to localize it (embedding? expansion? provider TTFT?). The `host_class` tag rules out a hardware change.

---

## 7. Scaling beyond the single-process model

Forward-looking (**Phase 11+**), documented now so today's architectural choices don't foreclose it.

- **When does ArchIntel need to scale horizontally?** When index throughput (many repos/large repos concurrently) exceeds one process, or when a single ChromaDB collection passes the ~1M-vector knee (§4). Single-process comfortably serves a team; an org-wide/SaaS deployment ([doc 14 §14.7](14-security.md#147-deployment-modes--their-security-profiles)) is the trigger.
- **The bottleneck at scale is embedding throughput** — bounded by the provider's rate limit, not by ArchIntel's CPU. Scaling out indexing means more concurrent embedding workers within the rate budget (or self-hosted/local embedders to remove the external limit).
- **Job queue path:** `jobs/queue.py` is an abstraction (in-process today) deliberately shaped like a task queue so it can be backed by **Celery/RQ** ([§8.1](08-tech-stack.md)) **without changing `core/`** — workers import the same `core.engine` (layering rule, [doc 24 §24.6](24-contributing.md#6-code-standards)) and pull jobs from the queue. `index_job` is already idempotent + checkpoint/resume ([doc 26 §6](26-failure-modes.md)), which is exactly what a distributed queue needs.
- **ChromaDB scaling path:** **embedded** (dev/CLI/SynapseOS-local) → **server mode** (shared backend, the default multi-user deployment) → **distributed / partitioned** (per-repo or per-package collections, or a clustered vector DB) once aggregate vectors exceed a single node. Each threshold: embedded → server when more than one process needs the store; server → distributed when total vectors or QPS exceed one node's HNSW comfort zone (§4). Per-repo collection isolation ([§2.6](02-architecture.md#26-chromadb-collection-schema)) makes partitioning natural — collections are already the shard unit.

Because the queue and store boundaries are already abstractions and `core/` is framework-free, the scale-out path is a deployment change, not a rewrite — which is the point of documenting it before it's needed.
