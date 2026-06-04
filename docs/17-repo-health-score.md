# 17. Repo Health Score

> Derived entirely from the gap layer ([Architecture §2.3](02-architecture.md#23-negative-retrieval-layer-gap-detection), [Data Models §4.3](04-data-models.md#43-gap)) and the call graph ([§6.4](06-pipeline-design.md#64-call-graph-construction)). Surfaced via [API §5.5](05-api-design.md#55-get-repo-gapsrepo_id)-adjacent endpoints. **Phase 3.5** (§17.7).

---

## 17.1 What it is

A single **0–100 health score** per repo that rolls the gap data up into one number a human can glance at — and four **sub-scores** that explain it. It is:

- **Displayed** on the web app's repo workspace landing page (§17.6),
- **Exportable** as an embeddable SVG badge for READMEs (§17.4),
- **Tracked over time** so you can see a repo get healthier (or rot) across commits (§17.3).

The four sub-scores, each 0–100:

| Sub-score | Measures | Built from |
|---|---|---|
| **test_coverage_score** | how much exported code is exercised by tests | `has_test` over exported chunks |
| **doc_coverage_score** | how much exported code is documented | non-trivial `docstring` over exported chunks |
| **staleness_score** | how current the code/docs are | `STALE_*` gaps ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) |
| **dead_code_score** | how little likely-dead code there is | `ORPHAN` gaps |

The score is **not** a new analysis — it's a presentation of data the gap detectors and call graph already produce. That keeps it cheap (computed in the same post-index pass) and consistent with what `/repo-gaps` reports.

---

## 17.2 Score formula

Let `E` = the set of **exported** chunks of type `function`/`method`/`class` (`is_exported == true`, [Data Models §4.2](04-data-models.md#42-chunk)) — the public API surface, which is what coverage/docs *should* exist for. Let `T` = all chunks.

### 17.2.1 Sub-scores

```
test_coverage_score = 100 * |{c in E : c.has_test}| / |E|

doc_coverage_score  = 100 * |{c in E : nontrivial(c.docstring)}| / |E|
                      # nontrivial = docstring present and length ≥ DOC_MIN_CHARS (default 10),
                      # excluding auto-generated/placeholder stubs

staleness_score     = 100 * (1 - Σ stale_weight(c) / |T|)
                      # stale_weight(c) ∈ [0,1] = the recency_factor of c's worst STALE_* gap
                      # (doc 09 §2.3.4 scoring); chunks with no staleness gap contribute 0

dead_code_score     = 100 * (1 - |{c in T : has_orphan_gap(c)}| / |T|)
```

`nontrivial()` deliberately rejects empty and stub docstrings so a repo can't game `doc_coverage_score` with `"""TODO"""` everywhere — it reuses the `UNDOCUMENTED` detector's triviality check ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)).

`staleness_score` is **weighted by severity** (via `recency_factor`), not a raw count, so one badly-stale doc hurts more than several mildly-aged ones — matching how gaps are scored ([Architecture §2.3.4](02-architecture.md#234-scoring)).

### 17.2.2 Overall

```
overall = w1*test_coverage + w2*doc_coverage + w3*staleness + w4*dead_code

# default weights (configurable via Settings, must sum to 1.0):
w1 = 0.35   # test coverage   — weighted highest; untested code is the biggest risk
w2 = 0.25   # doc coverage
w3 = 0.25   # staleness
w4 = 0.15   # dead code        — lowest; orphan detection is heuristic (doc 11 §11.5.4)
```

`dead_code` is weighted lowest because the `ORPHAN` detector is the noisiest/most heuristic ([doc 11 §11.5.4](11-eval-framework.md#1154-false-positive-categories--reduction)) — a high-confidence-but-wrong dead-code flag shouldn't tank an otherwise healthy repo. `test_coverage` is highest because untested exported code is the most actionable risk.

### 17.2.3 Edge cases & normalization

| Case | Handling |
|---|---|
| **Empty repo** (`|T| == 0`) | `overall = null`, displayed as "—" / "no code indexed". Not 0 (0 implies "bad", which is misleading). |
| **No exported chunks** (`|E| == 0`) | `test_coverage_score` and `doc_coverage_score` are `null` (undefined, not 0); `overall` is computed from the available sub-scores with weights **renormalized** over the non-null ones. A library with no public API isn't "0% documented." |
| **No tests at all** (`|{has_test}| == 0`, `|E|>0`) | `test_coverage_score = 0` (this *is* meaningful — genuinely untested). |
| **No staleness data** (repo too new / no commit history) | `staleness_score = 100` (nothing is stale) but a `staleness_confidence: low` flag is attached so the UI can note it's unestablished. |
| **Sub-score renormalization** | `overall = Σ(wᵢ·scoreᵢ for non-null i) / Σ(wᵢ for non-null i)` — weights always renormalize over present sub-scores so a `null` never silently counts as 0. |

All sub-scores and `overall` are clamped to `[0, 100]` and rounded to the nearest integer for display (full-precision floats stored).

---

## 17.3 Score history

Scores are computed after **every index and re-index** ([doc 12](12-reindex-strategy.md)) — they're a byproduct of the post-index gap pass, so there's no extra pipeline stage — and stored time-series in the registry:

```sql
repo_health_scores(
  id PK, repo_id, computed_at, commit_sha,
  overall, test_coverage, doc_coverage, staleness, dead_code,
  chunk_count, exported_count,
  INDEX(repo_id, computed_at)
)
```

- One row per index/re-index, so the table is a full history (not just "latest").
- `commit_sha` ties each score to the exact code state ([doc 09 §9.5](09-negative-retrieval-deep-dive.md#95-gap-freshness)), so a score is always reproducible/attributable to a commit.
- `chunk_count`/`exported_count` are stored alongside so a score change can be contextualized ("score dropped because 200 untested chunks were added", not noise).

### 17.3.1 Trend display
The web app renders the history as a **sparkline** on the health card (§17.6): the `overall` series over time, with hover showing the per-commit breakdown. Because each row has `commit_sha`, the trend can be cross-linked to what changed (and, with [webhooks doc 18](18-webhook-reindex.md), every push appends a point — so the sparkline becomes a live health-over-time view).

---

## 17.4 Badge export

`GET /repo-health/{repo_id}/badge` → an **SVG badge** in shields.io style, embeddable in a README:

```
ArchIntel Health: 82  [green]
```

- **Color thresholds:**

  | Range | Color |
  |---|---|
  | 80–100 | green |
  | 60–79 | yellow |
  | 40–59 | orange |
  | 0–39 | red |
  | null (empty/no API) | grey "—" |

- The endpoint returns `Content-Type: image/svg+xml` with cache headers (short TTL so it refreshes after re-index, but cacheable enough to survive README traffic).
- Markdown to embed: `![ArchIntel Health](https://<host>/api/v1/repo-health/{repo_id}/badge)`.
- **Auth note:** badges for **public** repos are unauthenticated (so they render in a public README); badges for **private** repos require a signed badge token (a per-repo opaque token in the URL) so embedding it doesn't leak the score publicly ([doc 14 §14.4](14-security.md#144-private-repo-exposure)). The badge never exposes code — only the numeric score and color.
- Optional `?style=flat|flat-square|for-the-badge` and `?sub=test|doc|staleness|deadcode` to render a specific sub-score badge.

---

## 17.5 API extension

### `GET /repo-health/{repo_id}`
Full health report:
```jsonc
{
  "repo_id": "a1b2c3d4",
  "overall": 82,
  "computed_at": 1751000000,
  "commit_sha": "a1b2c3d",
  "sub_scores": {
    "test_coverage": 76, "doc_coverage": 88, "staleness": 91, "dead_code": 70
  },
  "trend": [                                  // recent history for the sparkline (§17.3)
    { "computed_at": 1748000000, "commit_sha": "9f8e7d", "overall": 79 },
    { "computed_at": 1751000000, "commit_sha": "a1b2c3", "overall": 82 }
  ],
  "draggers": {                                // top 5 gaps pulling each sub-score down (§17.6)
    "test_coverage": [
      { "gap_id": "g_77af", "type": "untested",
        "symbol": "flask.app.Flask.dispatch_request", "severity": "high", "score": 0.81 }
    ],
    "doc_coverage":  [ /* ... */ ],
    "staleness":     [ /* ... */ ],
    "dead_code":     [ /* ... */ ]
  },
  "stale": false,                              // gap freshness flag (doc 09 §9.5)
  "staleness_confidence": "high"
}
```
The `draggers` are computed by taking, per sub-score, the highest-scored gaps of the relevant type(s) ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) — these are direct links into `/repo-gaps` ([§5.5](05-api-design.md#55-get-repo-gapsrepo_id)) so "what's dragging this down" is one click from "show me those gaps."

### `GET /repo-health/{repo_id}/badge`
SVG badge (§17.4). Errors: `404 repo_not_found`, `409 repo_not_ready` (gaps not computed yet → score unavailable).

---

## 17.6 Web UI

On the repo workspace landing page ([Folder Structure §web](03-folder-structure.md), `repo/[repoId]/page.tsx`):

- **Health score card** — the `overall` score as a large colored number (color per §17.4), with the four sub-scores as small labeled bars beneath.
- **Sub-score breakdown** — each sub-score row has a **"what's dragging this down"** disclosure that lists its top draggers (from the API `draggers` field) as gap chips; clicking a chip deep-links to the Gap dashboard ([Phase 3](07-phase-plan.md#phase-3)) filtered to that gap.
- **Trend sparkline** — the `overall` series over time (§17.3.1); hovering a point shows that commit's score + sub-scores, and (with diff-aware data, [doc 16](16-diff-aware-chat.md)) what changed between points.
- **Badge snippet** — a copy-to-clipboard markdown snippet for the README badge (§17.4).

The card answers, at a glance, *"is this codebase healthy, and if not, what should I fix first?"* — turning the gap layer's findings into a prioritized, trackable signal rather than a flat list.

---

## 17.7 Phase placement

**Phase 3.5** — immediately after gap detection lands in [Phase 3](07-phase-plan.md#phase-3) and before architecture visualization in [Phase 4](07-phase-plan.md#phase-4). Rationale:

- It is a **thin presentation layer** over Phase 3's gap + call-graph output — no new analysis, so it's a small increment that delivers outsized user-visible value right after the heavy Phase 3 work.
- It needs the **repo registry** ([Phase 0](07-phase-plan.md#phase-0)) for the `repo_health_scores` table and **gap detection** ([Phase 3](07-phase-plan.md#phase-3)) for the inputs — both present by 3.5.
- Slotting it before Phase 4 means the architecture-visualization work can surface health on graph nodes (a module's health, a hub's coverage) from day one.

Dependencies: gap detection ([Architecture §2.3](02-architecture.md#23-negative-retrieval-layer-gap-detection), [Phase 3](07-phase-plan.md#phase-3)), repo registry ([Phase 0](07-phase-plan.md#phase-0)). Exit criteria added to the [phase tracker (doc 10)](10-phase-tracker.md).
