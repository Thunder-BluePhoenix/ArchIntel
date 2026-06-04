# 11. Evaluation Framework

> Companion to the detector spec in [Pipeline §6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm) and the gap-eval mention in [Phase Plan Phases 1/3](07-phase-plan.md). This document is the full specification for how ArchIntel measures itself.

---

## 11.1 Why eval exists

RAG-over-code has many tunable knobs — chunk boundaries, embedding text composition, `top_k`, graph `expand_hops`, gap weights, injection thresholds ([doc 09 §9.1.3](09-negative-retrieval-deep-dive.md#913-the-injection-threshold)). **Every one of these is a guess until it is measured.** Tuning without eval is moving sliders in the dark: a change that "feels better" on one query routinely regresses ten others. The eval framework turns tuning into a measured, regression-guarded activity.

There are **three independent eval targets**, each with its own failure surface and its own script:

| Target | Question it answers | Script | Cost |
|---|---|---|---|
| **Retrieval quality** | Did we fetch the right chunks? | `scripts/eval_retrieval.py` | Cheap (embeddings + DB) |
| **Answer quality** | Given good chunks, is the answer good? | `scripts/eval_answers.py` | Expensive (judge LLM) |
| **Gap detector quality** | Are detected gaps real, and did we find the real ones? | `scripts/eval_gaps.py` | Cheap (static) |

These are kept separate because they fail independently: retrieval can be perfect while the answer hallucinates; the answer can be excellent while the gap detector floods false positives. Conflating them hides which stage regressed.

---

## 11.2 Golden dataset format

The golden dataset is a hand-curated set of `(question → expected outcome)` records pinned to specific repo commits, so results are reproducible forever (a repo's live HEAD moving never changes a golden record).

### 11.2.1 Record schema

```jsonc
// tests/fixtures/golden/<dataset>.jsonl   — one JSON object per line
{
  "id": "auth-untested-001",
  "question": "Which public functions in the auth module have no tests?",
  "repo_url": "https://github.com/archintel-fixtures/sample-flaskapp",
  "commit_sha": "a1b2c3d",                  // pinned; the golden answer is valid only at this SHA
  "query_intent": "gap_shaped",             // factual | relational | gap_shaped (doc 09 §9.1)
  "expected_chunk_ids": [                    // chunks that SHOULD be retrieved to answer well
    "c_9f1a...", "c_77be..."
  ],
  "expected_gap_ids": [                      // gaps that SHOULD be surfaced (gap-shaped queries)
    "g_3d21...", "g_88af..."
  ],
  "expected_symbols": [                       // optional: symbol_paths the answer should mention
    "app.auth.verify_token", "app.auth.login_user"
  ],
  "forbidden_symbols": [                       // optional: symbols whose mention = hallucination
    "app.auth.refresh_session"                 // does not exist at this SHA
  ],
  "difficulty": "medium",                    // easy | medium | hard (see §11.2.4)
  "notes": "verify_token and login_user are exported and untested at a1b2c3d; "
           "refresh_session was removed in a1b2c3d and must not be referenced."
}
```

Field reference:

| Field | Type | Purpose |
|---|---|---|
| `id` | str | Stable key; used in baseline snapshots and CI output. |
| `question` | str | The user query, verbatim. |
| `repo_url` + `commit_sha` | str | Reproducibility anchor; eval clones/uses the index at exactly this SHA. |
| `query_intent` | enum | Lets retrieval eval segment results by intent and validates the intent classifier ([doc 09 §9.1](09-negative-retrieval-deep-dive.md#91-intent-classification)). |
| `expected_chunk_ids` | list | Ground truth for precision/recall/MRR. |
| `expected_gap_ids` | list | Ground truth for gap-injection recall (gap-shaped queries). |
| `expected_symbols` | list | Soft signal for answer **completeness** (judge checks coverage). |
| `forbidden_symbols` | list | Hard signal for **hallucination** (any mention = automatic fail). |
| `difficulty` | enum | For segmented reporting; prevents an easy-heavy set from masking hard-query regressions. |
| `notes` | str | Human rationale; required so future maintainers understand *why* these are expected. |

> `expected_chunk_ids`/`expected_gap_ids` are **chunk/gap ids at the pinned SHA**. Because `chunk_id = hash(repo_id + path + symbol_path + content_hash)` ([Data Models §4.2](04-data-models.md#42-chunk)), they are stable as long as the SHA is. If the fixture repo is re-pinned to a new SHA, golden ids must be regenerated (see §11.2.3).

### 11.2.2 How golden datasets are created

Two-stage, **manual annotation with LLM assistance**:

1. **LLM-assisted draft.** A generator script (`scripts/gen_golden_draft.py`, eval tooling) indexes the fixture repo, then prompts a strong LLM: *"Propose 20 questions a developer onboarding to this repo would ask, spanning factual/relational/gap-shaped intents and easy/medium/hard difficulty. For each, list the chunks needed to answer it."* The LLM proposes `question`, `query_intent`, `difficulty`, and candidate chunk ids.
2. **Mandatory human verification.** A human reviews every draft record: confirms the question is realistic, **manually verifies** `expected_chunk_ids` by reading the code (the LLM's chunk guesses are *suggestions only*, never trusted), fills `forbidden_symbols`, and writes `notes`. Only human-verified records enter the committed dataset. The draft step saves typing; it never sets ground truth.

This split matters: if the LLM both generates *and* grades the ground truth, the eval measures the LLM's self-consistency, not the system. Humans own the truth.

### 11.2.3 Location & layout

```
tests/fixtures/
├── repos/                          # the fixture repos themselves (small, pinned)
│   ├── sample-flaskapp/            # python fixture (also used by chunker tests)
│   └── sample-tsservice/           # ts fixture
└── golden/
    ├── retrieval.jsonl             # records exercising retrieval quality
    ├── answers.jsonl               # records exercising answer quality (judge)
    ├── gaps.jsonl                  # records mapping to seeded gaps (§11.5)
    ├── seeds/                      # gap-seed manifests (§11.5.3)
    │   └── sample-flaskapp.seeds.json
    └── baselines/                  # regression snapshots (§11.6)
        └── <git_sha>__<timestamp>.json
```

### 11.2.4 Difficulty rubric

| Level | Characteristics |
|---|---|
| **easy** | Single-chunk answer; concept named literally in code; high vector similarity expected. |
| **medium** | 2–4 chunks; needs graph expansion or modest synonymy ("auth" → `verify_token`). |
| **hard** | Many chunks, cross-file reasoning, gap-shaped or relational; depends on resolver quality; low literal overlap. |

Reports are **always segmented by difficulty** — a regression on `hard` is the early-warning signal an aggregate average would hide.

### 11.2.5 Adding new entries as the system evolves

- Every confirmed real-world failure becomes a golden record (regression-driven growth — the dataset encodes bugs we never want back).
- Re-pinning a fixture to a newer SHA: run `scripts/regen_golden_ids.py` which re-indexes at the new SHA and **fails loudly** on any `expected_chunk_id` it can no longer resolve, forcing a human to re-verify rather than silently dropping coverage.
- Keep datasets balanced across `query_intent` and `difficulty`; the CI reporter prints the distribution so skew is visible.

---

## 11.3 Retrieval quality metrics

Computed by `scripts/eval_retrieval.py`. For each golden record it runs the retrieval pipeline ([doc 09 §9.4](09-negative-retrieval-deep-dive.md#94-negative-retrieval-at-query-time--full-flow)) and compares the returned chunk ids against `expected_chunk_ids`.

### 11.3.1 Definitions

Let `R_k` = the ordered list of top-k retrieved chunk ids, `E` = `expected_chunk_ids`.

- **Precision@k** = `|R_k ∩ E| / |R_k|` — of what we returned, how much was wanted. Penalizes noise.
- **Recall@k** = `|R_k ∩ E| / |E|` — of what was wanted, how much we found. Penalizes misses.
- **MRR (Mean Reciprocal Rank)** = `mean over records of (1 / rank_of_first_expected_chunk)`. Rewards putting a relevant chunk near the top; `0` if no expected chunk appears in `R_k`.

Reported at **k ∈ {1, 3, 5, 10}** and aggregated as macro-averages (mean over records, so each query counts equally regardless of `|E|`).

```python
def precision_at_k(retrieved, expected, k):
    topk = retrieved[:k]
    return len(set(topk) & set(expected)) / max(len(topk), 1)

def recall_at_k(retrieved, expected, k):
    topk = retrieved[:k]
    return len(set(topk) & set(expected)) / max(len(expected), 1)

def reciprocal_rank(retrieved, expected):
    for i, cid in enumerate(retrieved, start=1):
        if cid in expected:
            return 1.0 / i
    return 0.0
```

### 11.3.2 Three retrieval configurations measured separately

The same golden records are run under three pipeline configurations to isolate the contribution of each stage:

| Config | Pipeline | Isolates |
|---|---|---|
| **vector-only** | top-k vector search, no graph, no gaps | raw embedding/chunking quality |
| **graph-expanded** | vector + call-graph expansion ([§2.4](02-architecture.md#24-call-graph-traversal-design)) | value added by relational expansion |
| **gap-injected** | vector + graph + gap injection ([doc 09 §9.2](09-negative-retrieval-deep-dive.md#92-gap-injection-budget)) | value added by negative retrieval |

The expectation: graph-expanded should lift **recall** on `relational`/`hard` records without tanking precision; gap-injected should lift recall on `gap_shaped` records (measured against `expected_gap_ids`). If graph expansion *drops* precision sharply, `expand_hops` or the ranker needs tuning. This three-way breakdown is the primary tool for tuning the differentiators.

### 11.3.3 Reporting

`eval_retrieval.py` emits a JSON report and a console table:

```
RETRIEVAL EVAL — dataset=retrieval.jsonl  records=80  (sha=4f9a21c)
                          P@5     R@5     MRR     P@10    R@10
vector-only               0.61    0.58    0.72    0.49    0.74
graph-expanded            0.59    0.71    0.78    0.47    0.86
gap-injected              0.60    0.77    0.80    0.48    0.90
── by difficulty (gap-injected) ──
  easy   (n=30)           0.81    0.93    0.95
  medium (n=34)           0.58    0.76    0.79
  hard   (n=16)           0.36    0.55    0.58   ← watch this row
── by intent (gap-injected) ──
  factual    (n=33)       0.66    0.79
  relational (n=27)       0.55    0.80
  gap_shaped (n=20)       0.58    0.74
```

The console highlights the `hard` row and any cell that dropped vs the stored baseline (§11.6).

---

## 11.4 Answer quality metrics (LLM-as-judge)

Retrieval can be perfect and the answer still bad (ignores context, hallucinates, half-answers). `scripts/eval_answers.py` runs full `/chat` answers and grades them with a **judge LLM** against a fixed rubric. This is the expensive eval (two LLM calls per record: the system's answer + the judge's grade).

### 11.4.1 The four dimensions

| Dimension | Definition | How the judge checks it |
|---|---|---|
| **Groundedness** | Every claim is supported by a retrieved chunk; nothing invented. | Judge receives the answer + the exact chunks that were in context; flags any claim not traceable to them. |
| **Completeness** | Addresses all parts of the (possibly multi-part) question. | Judge decomposes the question into sub-questions and checks each is answered; cross-checks against `expected_symbols`. |
| **Citation accuracy** | Each cited `file:line_range` actually contains the claimed code. | Eval harness **deterministically** re-reads the cited lines from the pinned repo and diffs against the claim; the judge only adjudicates borderline cases. |
| **Hallucination** | No reference to nonexistent symbols. | Deterministic check against the symbol table + `forbidden_symbols`; any hit = automatic score 1. |

> Citation accuracy and hallucination are **partly deterministic** — we don't trust the judge to verify line numbers it could miscount. The harness verifies line ranges by direct file read; the judge handles semantic groundedness/completeness where judgment is genuinely needed.

### 11.4.2 Scoring rubric (1–5 per dimension)

| Score | Meaning (applied per dimension) |
|---|---|
| **5** | Flawless — fully grounded / complete / accurate / zero hallucination. |
| **4** | Minor issue — one trivial unsupported aside, or one sub-point thin. |
| **3** | Noticeable gap — a claim lacks support, or a sub-question is unanswered. |
| **2** | Serious — multiple unsupported claims or major omissions. |
| **1** | Failing — fabricated content / ignores the question / references nonexistent symbols. |

The judge returns structured JSON with a **mandatory rationale per dimension** (rationale-before-score, to reduce rating drift):

```jsonc
{
  "groundedness":      { "rationale": "...", "score": 5 },
  "completeness":      { "rationale": "...", "score": 4 },
  "citation_accuracy": { "rationale": "...", "score": 5 },
  "hallucination":     { "rationale": "...", "score": 5 },
  "overall_pass": true                       // pass = no dimension < 3 AND hallucination == 5
}
```

### 11.4.3 Judge configuration & bias controls

- **Judge ≠ answerer.** The judge uses a different provider/model than the one that produced the answer when possible (e.g. Claude answers, Gemini judges), to avoid a model rating its own style favorably. Configurable via `EVAL_JUDGE_PROVIDER`.
- **Determinism.** Judge runs at `temperature=0`; the rubric prompt is version-pinned (`prompts/eval_judge_v{N}.txt`) and the version is recorded in the baseline so rubric changes are visible as a step-change, not silent drift.
- **Inputs to the judge.** Question, the system answer, the exact context chunks (with ids/line ranges), `expected_symbols`, `forbidden_symbols`. The judge never sees the golden "expected answer" prose (there isn't one) — it grades against *context + question*, which is what groundedness actually means.

### 11.4.4 Reporting

```
ANSWER EVAL — dataset=answers.jsonl  records=40  judge=gemini-pro  rubric=v3
  groundedness      mean 4.6   pass% 95
  completeness      mean 4.1   pass% 88
  citation_accuracy mean 4.8   pass% 98   (deterministic line-verify)
  hallucination     mean 4.9   pass% 98
  OVERALL pass%     85          ← gate threshold: 80
  Failures: [auth-multipart-007 (completeness 2), graph-trace-012 (groundedness 2)]
```

---

## 11.5 Gap detector eval

Expands `scripts/eval_gaps.py` ([Phase Plan Phase 3](07-phase-plan.md#phase-3)). Measures whether the negative-retrieval layer ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) finds real gaps and doesn't invent fake ones.

### 11.5.1 Metrics

For a fixture repo with a **known, seeded** set of gaps `S` and a detected set `D`:

- **Precision** = `|D ∩ S| / |D|` — fraction of detected gaps that are genuine (low precision = noisy/false-positive-heavy).
- **Recall** = `|D ∩ S| / |S|` — fraction of known gaps detected (low recall = blind spots).
- **F1** = harmonic mean, reported for an at-a-glance single number.

Matching `D` to `S`: a detected gap matches a seed when `(type, primary_chunk_id)` agree (the natural key from [Data Models §4.3](04-data-models.md#43-gap)). Type-correct location-wrong and location-correct type-wrong are both counted as misses *and* false positives (they are genuinely wrong).

### 11.5.2 Per-detector breakdown

Precision/recall/F1 are reported **per family and per detector**, never only in aggregate — because a great coverage detector can mask a broken staleness detector:

```
GAP EVAL — repo=sample-flaskapp@a1b2c3d  seeded=37
  family       detector              P      R      F1     TP  FP  FN
  coverage     untested              0.91   0.95   0.93   19   2   1
  coverage     undocumented          0.88   0.90   0.89    9   1   1
  coverage     orphan                0.55   0.70   0.62    7   6   3   ← noisy
  coverage     no_error_handling     0.50   0.60   0.55    3   3   2   ← heuristic, expected lower
  consistency  docstring_drift       0.80   0.75   0.77    6   1   2
  consistency  doc_code_drift        0.70   0.67   0.68    4   2   2
  staleness    stale_doc             0.83   0.71   0.77    5   1   2
  TOTAL                              0.78   0.81   0.79
```

Each detector has its own **minimum-precision gate** (§11.6) because expectations differ: exact detectors (`untested`, built on call-graph `has_test`) must hit ~0.9; heuristic detectors (`orphan`, `no_error_handling`) are gated lower (~0.5) and labeled as such.

### 11.5.3 Seeding known gaps for recall

Recall requires *knowing* the true gap set. We construct fixtures with a **seed manifest** that records deliberately-introduced gaps:

```jsonc
// tests/fixtures/golden/seeds/sample-flaskapp.seeds.json
{
  "commit_sha": "a1b2c3d",
  "seeds": [
    { "type": "untested",        "symbol": "app.auth.verify_token",
      "how": "function is exported and intentionally has no test referencing it" },
    { "type": "undocumented",    "symbol": "app.billing.charge",
      "how": "exported function with docstring deliberately removed" },
    { "type": "docstring_drift", "symbol": "app.api.url_for",
      "how": "docstring documents param `_external`; signature uses `external`" },
    { "type": "stale_doc",       "symbol": "docs/config.md#Configuration",
      "how": "section committed before the config code it describes was last changed" },
    { "type": "orphan",          "symbol": "app.util.legacy_helper",
      "how": "defined, never referenced, not exported/entrypoint" }
  ]
}
```

Seeding methods, by family:
- **Coverage:** remove a test / delete a docstring / leave a function unreferenced — directly produces the condition the detector keys on.
- **Consistency:** introduce a controlled docstring↔signature mismatch, or reference a renamed symbol from a doc.
- **Staleness:** craft the fixture's git history so a doc commit predates the code commit it describes (the fixture repos carry **real, scripted commit histories** — `scripts/seed_fixtures.py` builds them with backdated commits so `last_modified_ts` deltas are genuine, not mocked).

`eval_gaps.py` reads the seed manifest as `S`, runs the detectors to get `D`, and computes the table above.

### 11.5.4 False-positive categories & reduction

Tracked so FPs are diagnosable, not just counted:

| FP category | Cause | Reduction lever |
|---|---|---|
| **Resolver-induced orphan** | A real caller wasn't resolved → chunk looks orphaned. | Improve resolver ([§6.4](06-pipeline-design.md#64-call-graph-construction)); gate `orphan` precision; exclude low-`call_resolution_rate` repos ([doc 21](21-chunking-quality-metrics.md)). |
| **Convention-test miss** | Test exists but links by naming convention the detector didn't catch → false `untested`. | Broaden test-linkage heuristics; lower confidence. |
| **Dynamic-doc false drift** | Docstring uses a format the parser misreads → false `docstring_drift`. | Tighten docstring parser; require higher confidence to emit. |
| **Generated-code noise** | Vendored/generated files slipped excludes → many fake gaps. | Strengthen discovery excludes ([§6.1 step 2](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)). |

Each FP found in eval is categorized; trends per category guide which lever to pull.

---

## 11.6 Regression tracking

Eval is worthless if results aren't compared over time. Every full eval run writes a **baseline snapshot**, and CI compares against the last committed baseline.

### 11.6.1 Storage & format

```
tests/fixtures/golden/baselines/<git_sha>__<unix_ts>.json
```

```jsonc
{
  "git_sha": "4f9a21c",
  "timestamp": 1751000000,
  "phase": 3,                              // phase completion this run corresponds to
  "embedding_model": "voyage-code-3",      // results are only comparable within the same embedder
  "judge": { "provider": "gemini", "model": "gemini-pro", "rubric_version": 3 },
  "retrieval": {
    "vector_only":   { "p@5": 0.61, "r@5": 0.58, "mrr": 0.72 },
    "graph_expanded":{ "p@5": 0.59, "r@5": 0.71, "mrr": 0.78 },
    "gap_injected":  { "p@5": 0.60, "r@5": 0.77, "mrr": 0.80 },
    "by_difficulty": { "hard": { "p@5": 0.36, "r@5": 0.55 } }
  },
  "answers": { "groundedness": 4.6, "completeness": 4.1, "overall_pass_pct": 85 },
  "gaps": { "precision": 0.78, "recall": 0.81, "f1": 0.79,
            "per_detector": { "coverage.untested": {"p":0.91,"r":0.95} } }
}
```

The latest committed baseline is symlinked/pointed to by `baselines/CURRENT.json` for easy CI lookup.

### 11.6.2 CI integration

Run on every **phase completion** (and on PRs labeled `eval`):

```
1. Build the index for each fixture repo at its pinned SHA.
2. Run eval_retrieval.py + eval_gaps.py (fast).        # always
3. Run eval_answers.py (judge LLM).                    # phase-completion / labeled only (§11.7)
4. Compare to baselines/CURRENT.json.
5. FAIL the build if any GATE is breached:
     - retrieval gap_injected P@5 < 0.55                     (absolute floor)
     - retrieval gap_injected P@5 dropped > 0.05 vs baseline (relative regression)
     - retrieval hard-bucket R@5 dropped > 0.07 vs baseline
     - gaps coverage.untested precision < 0.85               (exact-detector floor)
     - gaps overall recall dropped > 0.05 vs baseline
     - answers overall_pass_pct < 80
6. On pass: write a new baseline snapshot artifact (committed when the phase is merged).
```

Gates are **two-sided**: absolute floors catch "never ship below this," relative deltas catch "this PR made it worse even if still above the floor." Both are needed.

### 11.6.3 Reading baseline history (dashboard)

`scripts/eval_dashboard.py` renders the `baselines/` directory as a trend table/sparkline (text or simple HTML):

```
metric                  phase1  phase2  phase3  phase3.5  Δ-last
retrieval P@5 (gap)        —      0.54    0.60    0.60     +0.00
retrieval R@5 hard         —      0.41    0.55    0.55     +0.00
gaps F1                    —       —      0.79    0.81     +0.02
answers pass%              —      0.79    0.85    0.86     +0.01
```

Rule for reading it: a single dipping cell is investigated; the embedding-model column is checked first because **baselines are only comparable within the same embedder** (cosine scales differ — see [doc 09 §9.3.2](09-negative-retrieval-deep-dive.md#932-algorithm-sketch)). Switching embedders starts a fresh baseline lineage.

---

## 11.7 Eval schedule

| When | What runs | Why this cadence |
|---|---|---|
| **Every commit / PR** | Unit-level retrieval + gap eval on a **small subset** (`--quick`, ~10 records, 1 fixture); chunker/resolver unit tests. | Fast (<1 min), no judge LLM cost; catches gross regressions immediately. |
| **Every phase completion** (and `eval`-labeled PRs) | Full `eval_retrieval.py` + `eval_gaps.py` over all golden datasets; writes a baseline. | Comprehensive but only when a milestone lands; gates the phase exit ([doc 10](10-phase-tracker.md) cross-cutting). |
| **Manual / nightly (opt-in)** | `eval_answers.py` (LLM-as-judge) full run. | Expensive (judge LLM per record); run before releases or when tuning prompts; not on every commit to control cost ([doc 20](20-cost-tracking.md)). |

This tiering keeps per-commit CI cheap while guaranteeing that no phase is declared complete without a full, gated, baseline-compared eval — and that the costly judge eval is run deliberately, not accidentally on every push.
