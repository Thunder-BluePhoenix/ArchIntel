# 9. Negative Retrieval — Deep Dive

This document expands the negative-retrieval layer introduced in [Architecture §2.3](02-architecture.md#23-negative-retrieval-layer-gap-detection) and specified algorithmically in [Pipeline §6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm). Those docs cover *how gaps are detected and stored offline*. **This doc covers what happens at query time** — when and how stored gaps are pulled into a chat answer, the token economics of doing so, the future "embedding-hole" detector, freshness policy, and how all of it interacts with the call graph.

The `Gap` record referenced throughout is defined in [Data Models §4.3](04-data-models.md#43-gap).

---

## 9.1 Intent classification

Negative retrieval is *conditional*: most queries don't want gap context, and injecting it indiscriminately wastes tokens and dilutes answers. `reasoning/intent.py` classifies every incoming query into one (or more) of three intents and decides whether to inject gap context.

### 9.1.1 The three intents

| Intent | Meaning | Example | Retrieval behavior |
|---|---|---|---|
| **factual** | Asks what code *is* / does. | "What does `dispatch_request` do?" | Vector retrieval only (presence signals). |
| **relational** | Asks how code *connects*. | "What calls the dispatcher?" | Vector + **call-graph expansion** ([§2.4](02-architecture.md#24-call-graph-traversal-design)). |
| **gap-shaped** | Asks what's *missing / wrong / stale*. | "Which public functions have no tests?" | Vector + **gap injection** (this doc). |

These are **not mutually exclusive**. A single query can be `relational + gap-shaped` ("what depends on the untested parts of auth?"). The classifier returns a struct, not a single label:

```python
class QueryIntent(BaseModel):
    factual: float        # 0..1 confidence
    relational: float     # 0..1
    gap_shaped: float     # 0..1
    gap_families: list[GapFamily] = []   # which families the query implicates, if any
    inject_gaps: bool                    # final decision (see §9.1.3)
    gap_confidence: Literal["high","low"]# how sure we are gaps belong here
    signals: list[str] = []              # which keywords/embedding hits fired (for transparency)
```

### 9.1.2 Signals that raise `gap_shaped`

Two parallel signal sources feed the `gap_shaped` score.

**(a) Keyword / lexical signals.** A curated lexicon, matched case-insensitively against the query (stemmed; multi-word phrases matched as units). Each term maps to the gap family it most implicates:

| Trigger term / phrase | Implicated family |
|---|---|
| `untested`, `no test`, `not tested`, `missing test`, `coverage`, `test coverage` | coverage |
| `undocumented`, `no docs`, `missing docs`, `not documented` | coverage |
| `dead code`, `orphan`, `unused`, `never called`, `not called` | coverage |
| `missing` (generic — weaker weight; see edge cases) | coverage |
| `inconsistent`, `drift`, `mismatch`, `doc says`, `docstring wrong`, `broken` | consistency |
| `deprecated` | consistency / staleness |
| `stale`, `outdated`, `out of date`, `old`, `hasn't changed`, `not updated` | staleness |

> The canonical lexicon lives in `reasoning/intent.py` as `GAP_LEXICON: dict[str, GapFamily]` and is the single source of truth. The trigger set the spec requires verbatim: **untested, missing, outdated, stale, undocumented, no test, broken, drift, coverage, inconsistent, dead code, orphan, deprecated, never called, unused** (`stale` appears once; duplicates collapsed).

Each matched term contributes a per-term weight `kw_weight(term)`. Strong, unambiguous phrases (`no test`, `dead code`, `never called`) weight ~1.0; generic single words that have non-gap meanings (`missing`, `old`, `broken`) weight ~0.4 because they're polysemous ("missing argument", "old version of the library"). The lexical score is:

```
kw_score = clamp(0, 1, max over matched terms of kw_weight(term)
                      + 0.15 * (count_distinct_matched_terms - 1))   # small bonus for multiple hits
```

**(b) Embedding signals.** Keyword matching misses paraphrases ("areas the team forgot to verify", "code nobody exercises"). We keep a small set of **family prototype embeddings** — a handful of canonical gap-question phrasings per family, embedded once with the same model as the repo collection ([Pipeline §6.3](06-pipeline-design.md#63-embedding-strategy)) and cached. The query embedding is compared to each prototype:

```
emb_score = max cosine(query_vec, prototype_vec) over all gap prototypes
gap_families ← families whose prototype cleared EMB_FAMILY_THRESHOLD (0.55)
```

**Combined `gap_shaped` score:**

```
gap_shaped = max(kw_score, EMB_WEIGHT * emb_score)      # EMB_WEIGHT = 0.85
```

`max` (not sum) so that one strong signal alone qualifies, but a borderline lexical hit isn't double-counted with a borderline embedding hit into a false positive.

### 9.1.3 The injection threshold

```
GAP_INJECT_THRESHOLD       = 0.50    # at/above → inject, high confidence
GAP_INJECT_SOFT_THRESHOLD  = 0.30    # between soft and hard → inject, LOW confidence
                                     # below soft → do not inject (unless §9.1.4 fires)
```

Decision:

```python
if gap_shaped >= GAP_INJECT_THRESHOLD:
    inject_gaps, gap_confidence = True, "high"
elif gap_shaped >= GAP_INJECT_SOFT_THRESHOLD:
    inject_gaps, gap_confidence = True, "low"
else:
    inject_gaps, gap_confidence = adjacency_gate(query, retrieved_chunks)  # §9.1.4
```

`include_gaps=false` on the `ChatRequest` ([Data Models §4.6](04-data-models.md#46-chat-models)) hard-disables all of this regardless of score.

### 9.1.4 Edge case — surface-factual queries that benefit from gaps

"How does authentication work?" is lexically factual (no trigger terms) and may score `gap_shaped ≈ 0.1`. But if the auth code is riddled with untested, undocumented, or stale chunks, the *most useful* answer mentions that. We don't want to miss it.

**Adjacency gate (`adjacency_gate`)**: after vector retrieval produces seed chunks (the query path runs retrieval first; see §9.4), check whether those *retrieved* chunks have gaps attached. If a meaningful fraction do, inject — even though the query wasn't gap-shaped.

```
seed_chunks         = top-k vector results for the query
gapped_seeds        = [c for c in seed_chunks if gap_store.has_gaps(c.chunk_id)]
gap_density         = len(gapped_seeds) / len(seed_chunks)

if gap_density >= ADJACENCY_DENSITY_THRESHOLD (0.30)
   and max_seed_gap_severity >= MEDIUM:
       inject_gaps     = True
       gap_confidence  = "low"          # query didn't ask; we're volunteering
       gaps_source     = "adjacency"    # vs "intent"
else:
       inject_gaps     = False
```

So "how does auth work" surfaces, say, *"note: `verify_token` (central to this flow) has no test and its docstring describes a `ttl` param that no longer exists"* — appended as secondary context, clearly marked as volunteered. This is the single most valuable behavior of the layer for onboarding-style questions.

### 9.1.5 Interaction with the fallback — "when unsure, inject but mark low-confidence"

The design bias is **recall over precision for gap context, paid for with honest labeling**. Whenever injection happens at `gap_confidence == "low"` (soft-threshold band *or* adjacency-gated), the injected gaps are:

1. Capped harder (fewer gaps; see §9.2.2).
2. Labeled in the prompt as *possibly-relevant* rather than *answer-defining* (§9.2.4).
3. Surfaced in the response with `via="gap"` **and** a `confidence:"low"` marker on the citation, so the UI can render them as a muted "you might also want to know" strip rather than primary citations.

The LLM is instructed (§9.2.4) that low-confidence gaps may be ignored if irrelevant to the actual question — it is not forced to mention them. This prevents the classic failure where volunteered context derails an answer.

```
Decision matrix:
  gap_shaped >= 0.50                      → inject, high conf, full cap
  0.30 <= gap_shaped < 0.50               → inject, low conf, reduced cap
  gap_shaped < 0.30, adjacency fires      → inject, low conf, reduced cap, source="adjacency"
  gap_shaped < 0.30, adjacency quiet      → no injection
  include_gaps=false (request)            → never inject
```

---

## 9.2 Gap injection budget

Gap context competes with code context for a finite prompt window. The rule: **gaps never displace retrieved code chunks — they are appended after, within a separate reserved sub-budget.** If the code context alone fills the window, gaps are dropped (and the response notes `gaps_truncated:true`).

### 9.2.1 Token budget allocation

Let `W` = the provider's usable context window minus a fixed reservation for the system prompt, conversation history, and the model's output (`max_output_tokens`). The remaining **context budget** `C` is partitioned:

| Segment | Share of `C` | Purpose |
|---|---|---|
| **Code context** (vector + graph chunks) | **80%** (`C_code`) | Primary presence signals. Always filled first. |
| **Gap context** | **15%** (`C_gap`) | Absence signals. Filled from leftover after code, capped at this ceiling. |
| **Headroom** | **5%** | Safety margin against tokenizer drift / formatting overhead. |

Concretely (illustrative, Claude primary, large window):

```
window               = 200,000 tokens (provider-reported)
- system prompt       ≈   1,500
- history (budgeted)  ≤   8,000
- max_output_tokens   =   4,000
─────────────────────────────────
context budget  C     ≈ 186,500
  C_code  (80%)       ≈ 149,200
  C_gap   (15%)       ≈  27,975  ← hard ceiling for the gap section
  headroom (5%)       ≈   9,325
```

Two important rules:

- **Gap budget is a ceiling, not a floor.** Each injected gap is small (title + detail + suggestion + one evidence snippet ≈ 80–200 tokens). The *count* cap (§9.2.2) almost always binds before `C_gap` does. `C_gap` exists only to guarantee gaps can never crowd out code on a small-window provider (e.g. a local Ollama model with an 8k window — there `C_gap` may shrink to a couple of gaps' worth, and the count cap is reduced accordingly).
- **Code-first fill.** The context assembler ([retrieval/context.py](03-folder-structure.md)) packs code chunks until `C_code` is reached, *then* packs gaps until the smaller of `C_gap` or the count cap. Leftover code budget does **not** flow to gaps; leftover gap budget is simply unused.

### 9.2.2 Maximum number of gaps injected

```
GAP_CAP_HIGH_CONF = 5     # gap_confidence == "high"
GAP_CAP_LOW_CONF  = 3     # gap_confidence == "low" (soft-band or adjacency)
GAP_CAP_SMALL_CTX = 2     # provider context window < 16k tokens
```

The effective cap is `min(applicable caps, gaps that fit in C_gap)`. Default headline number: **up to 5 gaps** for a clearly gap-shaped query, **up to 3** for a volunteered/uncertain one.

### 9.2.3 Ranking gaps against retrieved chunks

Code chunks and gaps are **not** thrown into one ranked pool — they occupy separate budgets, so they don't directly compete. But two ranking questions remain:

**(a) Which gaps get the limited gap slots?** Gaps are ranked by a *query-aware* re-score, not just their stored offline `score`:

```
gap_rank = 0.5 * gap.score                              # offline severity/impact (Data Models §4.3)
         + 0.3 * relevance(gap.primary_chunk, query)    # is this gap on a chunk relevant to the question?
         + 0.2 * adjacency_bonus                         # +1 if primary_chunk ∈ retrieved seed chunks
```

`relevance(...)` = max cosine between the query vector and the gap's primary-chunk vector. This ensures that for "how does auth work", we surface gaps on *auth* chunks, not the globally-highest-severity gap elsewhere in the repo. `adjacency_bonus` strongly favors gaps on chunks already in the code context — those are the ones the user is implicitly looking at.

**(b) Ordering within the gap section.** Sorted by `gap_rank` descending, then grouped by family (coverage → consistency → staleness) for readability.

### 9.2.4 How gaps are presented to the LLM

Gaps go in a **clearly delimited section after the code context**, with a header that frames them as *absence* signals — critical, because an LLM shown a gap record without framing might treat "function has no test" as a fact to describe rather than a caveat to surface. The framing differs by confidence.

System-prompt instruction (excerpt, lives in `reasoning/prompts.py`):

```
The CODE CONTEXT below contains source retrieved from the repository — these are
things that EXIST. The optional GAP CONTEXT section lists ABSENCE and INCONSISTENCY
signals computed by static analysis — things that are MISSING, UNTESTED, INCONSISTENT,
or STALE. Treat gap items as caveats and findings, not as code to explain.

- If the user's question is about quality, coverage, staleness, or what is missing,
  use the GAP CONTEXT directly to answer.
- If the gaps are marked [low-confidence], they were volunteered because they touch
  code relevant to the question. Mention them only if genuinely useful; you may ignore
  them if they do not help answer what was asked.
- Always attribute a gap to its file and symbol. Never invent gaps not listed here.
```

### 9.2.5 Example gap-context prompt snippet

What the assembler actually appends to the prompt (high-confidence example):

```
────────────────────────── GAP CONTEXT (absence signals) ──────────────────────────
These are findings from static analysis, NOT retrieved code. Each is something
missing, untested, inconsistent, or stale.

[COVERAGE · HIGH · score 0.81]  Untested public function
  symbol : flask.app.Flask.dispatch_request
  file   : src/flask/app.py:1402-1460
  finding: Exported method with high fan-in (called_by=14) and no incoming test edge.
  suggest: Add a unit test invoking dispatch_request with a routed request.

[CONSISTENCY · MEDIUM · score 0.62]  Docstring/signature drift
  symbol : flask.app.Flask.url_for
  file   : src/flask/app.py:1110-1188
  finding: Docstring documents parameter `_external` but the current signature
           has no such parameter (likely renamed to `external`).
  related : docstring block at src/flask/app.py:1112-1140

[STALENESS · LOW · score 0.44]  Stale documentation
  symbol : docs/quickstart.md "Configuration" section
  file   : docs/quickstart.md:88-140
  finding: Section last edited at commit a1b2c3 (2023-04); the config code it
           describes (flask.config.Config) changed as recently as commit f8e9d0 (2026-02).
────────────────────────────────────────────────────────────────────────────────────
```

Low-confidence variant — same format, but the header reads `GAP CONTEXT (possibly-relevant — volunteered)` and each item is prefixed `[low-confidence]`:

```
──────────────── GAP CONTEXT (possibly-relevant — volunteered) ────────────────
[low-confidence] [COVERAGE · MEDIUM · score 0.58]  Untested function
  symbol : myapp.auth.verify_token
  file   : myapp/auth.py:44-79
  finding: Central to the authentication flow you asked about (called_by=9) and
           has no test edge.
  suggest: Add a test exercising verify_token with valid and expired tokens.
────────────────────────────────────────────────────────────────────────────────
```

---

## 9.3 Embedding-space hole detection (Phase 9+ / future work)

> **Status: SPEC ONLY. Not in Phases 0–8.** This is documented now so the data model and retrieval seams can accommodate it later. See [Phase Plan](07-phase-plan.md) — this would be a "Phase 9".

### 9.3.1 The concept

The gap store ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) detects **known violations of rules** — every gap type is something we explicitly look for (untested, drift, stale). These are *known unknowns*: we know what categories of absence to enumerate.

Embedding-hole detection finds *unknown unknowns*: regions of concept-space where the **query implies code should exist but nothing in the repo is close to it.** It doesn't check a rule — it observes that retrieval itself came up weak.

| | Gap store (§6.5) | Embedding-hole detection (this section) |
|---|---|---|
| Detects | Known rule violations | Unanticipated coverage holes |
| Trigger | Offline, post-index, rule-driven | Online, per-query, similarity-driven |
| Knows what it's looking for? | Yes (enumerated `GapType`s) | No — emergent from the query |
| Example | "`f()` is exported but untested" | "You asked about rate-limiting; nothing in this repo embeds near 'rate limiting' — it may not be implemented" |
| Failure mode | Misses things no rule covers | Noisy; low similarity ≠ definitely absent |

### 9.3.2 Algorithm sketch

```
def detect_embedding_hole(query_vec, top_k_chunks) -> HoleSignal | None:
    if not top_k_chunks:
        return HoleSignal(kind="empty", confidence=1.0)   # nothing retrieved at all

    s1   = cosine(query_vec, top_k_chunks[0].vec)          # best match similarity
    mean = mean(cosine(query_vec, c.vec) for c in top_k_chunks)
    # "confidence gap": how far the best match falls below what a solid hit looks like
    margin = HOLE_REF_SIMILARITY - s1                      # HOLE_REF_SIMILARITY ≈ 0.45 (model-calibrated)

    if s1 < HOLE_HARD_THRESHOLD (0.30):
        return HoleSignal(kind="likely_absent", best_sim=s1, confidence=high)
    if s1 < HOLE_SOFT_THRESHOLD (0.42) and (s1 - mean) < FLATNESS_EPS:
        # nearest is weak AND the whole neighborhood is uniformly weak/flat → diffuse coverage
        return HoleSignal(kind="underdeveloped", best_sim=s1, confidence=medium)
    return None
```

Key ideas:
- **Absolute weakness** (`s1` very low) ⇒ the concept is likely *not implemented*.
- **Flat + weak neighborhood** (best ≈ mean, both low) ⇒ the area exists but is thin / underdocumented (no chunk stands out as "the place this lives").
- Thresholds are **embedding-model-calibrated** (recorded per collection via `embedding_model`), because absolute cosine scales differ across embedders — a fixed 0.45 is meaningless without calibration. Calibration: at index time, sample intra-repo query/chunk pairs to estimate the model's "solid hit" similarity distribution, store its percentiles on the `RepoRecord`.

### 9.3.3 How it feeds the answer

A `HoleSignal` becomes a special, clearly-labeled context note (never a fabricated citation):

```
────────────────── RETRIEVAL CONFIDENCE NOTE ──────────────────
The closest code to this question scored only 0.28 similarity (a solid match for
this repo is ≈0.45+). The concept you asked about may be underdocumented, named
differently, or not implemented in this repository. Answer cautiously and say so.
────────────────────────────────────────────────────────────────
```

The LLM is instructed to translate this into an honest hedge, e.g.: *"I found some loosely related code (`X`), but nothing closely matches 'rate limiting' — this repo may not implement it, or it may live under a different name. Here's the closest I found…"* This converts a silent low-quality RAG answer into an explicit, trustworthy "this might be a gap" — the embedding-space analogue of negative retrieval.

### 9.3.4 Relation to the rest of the system

- It runs in the **query path** (after vector search, before prompt assembly), unlike the offline gap store.
- A confirmed `likely_absent` hole could optionally be *written back* as a provisional `GapType.COVERAGE` candidate (with low confidence and `detector="embedding_hole"`) for human review — bridging the unknown-unknown into the known-unknown store over time. (Phase 9+ stretch.)
- Adds no new required fields to `Chunk`; needs only the per-collection similarity calibration on `RepoRecord`.

---

## 9.4 Negative retrieval at query time — full flow

The complete query path with negative retrieval active. Steps ⑨–⑬ extend the base query path from [Architecture §2.2](02-architecture.md#22-data-flow-github-url--answer).

```
User question
  │
  ① INTENT (reasoning/intent.py)
  │    compute factual / relational / gap_shaped scores + gap_families
  │    (defer final inject decision if adjacency gate may be needed — needs step ②)
  ▼
  ② VECTOR RETRIEVAL (retrieval/retriever.py)
  │    embed query → top-k seed chunks (scoped to repo_id), with similarities
  ▼
  ② b GAP DECISION (finalize)
  │    if gap_shaped ≥ 0.50            → inject (high)
  │    elif ≥ 0.30                     → inject (low)
  │    else run adjacency_gate(seeds)  → inject (low, source=adjacency) or skip
  │    (optional Phase 9+: embedding-hole check on seeds → HoleSignal)
  ▼
  ③ CALL-GRAPH EXPANSION (retrieval/expander.py)
  │    expand seeds by callers/callees, expand_hops, within C_code budget (§2.4)
  ▼
  ④ GAP FETCH + RE-RANK (gaps + retrieval/ranker.py)   [only if injecting]
  │    pull gaps for {seed chunks ∪ gap_family matches}; re-score by gap_rank (§9.2.3);
  │    take top N (cap from §9.2.2); expand gap-adjacent graph context (§9.6)
  ▼
  ⑤ CONTEXT ASSEMBLY (retrieval/context.py)
  │    pack CODE CONTEXT into C_code, then GAP CONTEXT into C_gap (§9.2.1/9.2.4)
  ▼
  ⑥ PROMPT BUILD → LLMProvider (Claude→Gemini→Ollama) → stream
  ▼
  Answer + citations (via = vector | graph | gap; gap citations carry confidence)
```

### 9.4.1 Worked example (a) — explicitly gap-shaped

**Query:** *"Which public functions have no tests?"*

| Stage | Result |
|---|---|
| **Intent** | `kw_score`: matches `no test`(~1.0) → `gap_shaped = 1.0`. `gap_families=[coverage]`. `inject_gaps=True`, `gap_confidence="high"`. `factual=0.2, relational=0.1`. |
| **Vector retrieval** | Query is broad; top-k returns a scattered set of public functions (moderate similarities ~0.4–0.5). These seeds matter less than the gap store here. |
| **Gap decision** | High-confidence inject. Cap = 5. |
| **Gap fetch + re-rank** | Query the gap store filtered to `family=coverage, type=untested, is_exported=true`, sorted by `gap_rank`. `relevance(...)` is near-uniform (no specific subject), so ranking falls back to offline `score` (severity × impact) → the highest-fan-in untested public functions float up. |
| **Graph expansion** | For each surfaced gap's hub function, fetch its top callers (§9.6) so the answer can say *what depends on it*. |
| **Context** | Small CODE CONTEXT (the implicated functions' signatures), large-ish GAP CONTEXT (5 untested-function findings). |
| **Answer** | *"This repo has N untested public functions. The most impactful: (1) `Flask.dispatch_request` (src/flask/app.py:1402) — called by 14 sites, no test; (2) … . Listed in order of fan-in. Adding tests to (1) and (2) covers the highest-risk surface."* Citations: 5 `via=gap` (high conf) + a few `via=graph` for the callers. |

### 9.4.2 Worked example (b) — implicitly gap-shaped

**Query:** *"How does authentication work?"*

| Stage | Result |
|---|---|
| **Intent** | No lexical triggers. `emb_score` vs gap prototypes ~0.2 → `gap_shaped ≈ 0.15` (< soft threshold). `factual=0.9, relational=0.5`. Final inject decision **deferred** to adjacency gate. |
| **Vector retrieval** | Strong hits on the auth flow: `login_user`, `verify_token`, `AuthMiddleware.__call__`, `User.check_password` (similarities ~0.6–0.75). |
| **Adjacency gate** | Of 8 seed chunks, 3 have gaps (`verify_token` untested, `verify_token` docstring drift on a `ttl` param, `login_user` calls `db.execute` with no error handling). `gap_density = 3/8 = 0.375 ≥ 0.30`, max severity = MEDIUM → **inject, low confidence, source=adjacency**. Cap = 3. |
| **Graph expansion** | Normal relational expansion (auth is `relational=0.5`): pull `verify_token`'s callers/callees to show the flow. |
| **Gap fetch + re-rank** | Gaps restricted to the seed chunks; `adjacency_bonus` applies to all. Top 3 selected. |
| **Context** | Large CODE CONTEXT (full auth flow). Small GAP CONTEXT labeled *possibly-relevant — volunteered*, 3 low-confidence items. |
| **Answer** | Primary answer explains the auth flow normally (factual). Then a clearly-set-off note: *"A few things worth flagging about this flow: `verify_token` has no test and its docstring still documents a `ttl` parameter that no longer exists; `login_user` runs a DB query without error handling."* The LLM was free to omit these but they're directly relevant, so it includes them. Citations: code chunks `via=vector/graph`; 3 `via=gap, confidence=low` rendered as a muted strip. |

The contrast: in (a) gaps *are* the answer; in (b) gaps are a *value-added caveat* the user didn't explicitly ask for — exactly the onboarding superpower from [Overview §1.2](01-project-overview.md#12-the-problem-it-solves).

---

## 9.5 Gap freshness

Gaps are computed once post-index ([Pipeline §6.1 step 8](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)) and cached in the gap store. A repo indexed 30 days ago has 30-day-old gaps, and the underlying repo may have moved on (new commits on the default branch). We must (a) not silently serve stale findings as fact, and (b) define when to recompute.

### 9.5.1 Staleness policy

ArchIntel indexes a **pinned commit SHA** ([§6.1 step 1](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)), so gaps are never "wrong" *relative to that SHA* — they're wrong only relative to the *live* repo. Two distinct ages matter:

- **Index age** = now − `indexed_at`. The gaps are exactly correct for the indexed SHA; index age only matters insofar as the live repo has advanced.
- **Drift** = does the live default branch HEAD differ from the indexed `commit_sha`?

Policy:

| Condition | Action |
|---|---|
| Gaps computed for current `commit_sha`, index age < `GAP_FRESH_DAYS` (default 7) | Serve as-is. |
| Index age ≥ `GAP_FRESH_DAYS` **or** live HEAD ≠ indexed SHA | Serve cached gaps **with a freshness warning** (`stale: true`), and surface a "re-index available" affordance. |
| `force_reindex` or explicit re-index requested | Recompute: re-clone at new SHA, diff chunks, recompute gaps for affected neighborhoods ([§6.1 re-index path](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)). |
| Repo state < `DETECTING_GAPS` | Gaps not yet available → `409 repo_not_ready` ([API §5.5](05-api-design.md#55-get-repo-gapsrepo_id)). |

We deliberately **do not auto-recompute** on read (it's expensive and requires a clone). Freshness is *communicated*, and recompute is *offered*. A background "refresh stale repos" job ([jobs/](03-folder-structure.md)) is a later option but is opt-in per deployment.

### 9.5.2 Lightweight drift check

Detecting "live HEAD ≠ indexed SHA" without a full clone: a single `git ls-remote <url> <ref>` returns the remote head SHA cheaply (no checkout). The status endpoint can perform this on demand (cached briefly) to set `head_drifted`.

### 9.5.3 API surface for gap age

Add `gaps_computed_at` (and drift info) to the relevant models. Extends [Data Models §4.5](04-data-models.md#45-repo--index-models) / [§4.3](04-data-models.md#43-gap):

```python
class RepoStatus(BaseModel):
    # ... existing fields ...
    gaps_computed_at: int | None = None   # unix ts of last gap run; None if never
    gaps_commit_sha: str | None = None    # SHA the gaps were computed against
    head_drifted: bool | None = None      # live HEAD != gaps_commit_sha (if checked)
```

The `/repo-gaps` response envelope ([API §5.5](05-api-design.md#55-get-repo-gapsrepo_id)) gains:

```json
{
  "repo_id": "a1b2c3d4",
  "gaps_computed_at": 1748332800,
  "gaps_commit_sha": "a1b2c3d",
  "index_age_days": 31,
  "stale": true,
  "head_drifted": true,
  "freshness_note": "Gaps were computed 31 days ago against a1b2c3d; the repo's default branch has since advanced. Re-index to refresh.",
  "total": 214,
  "...": "..."
}
```

And in chat, when gap context is injected from a stale store, the response's `gaps_referenced` are accompanied by a `gaps_stale:true` flag, and the prompt's GAP CONTEXT header notes the age so the model can hedge ("as of the last index 31 days ago…").

---

## 9.6 Interaction with the call graph

A gap on a function is far more actionable when the answer shows **what depends on it**. A surfaced gap therefore triggers a *small, separate* graph expansion around its primary chunk.

### 9.6.1 Why

A coverage gap on a leaf helper (`called_by=[]`) and one on a hub (`called_by=20`) read identically in isolation, but the hub gap is dramatically more important and more actionable — "this untested function is called by 20 places, including the request dispatcher" tells the user *why to care* and *what's at risk*. The call graph supplies that. This is the same `impact` signal used in offline scoring ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)), now made *visible in the answer*.

### 9.6.2 Gap-adjacent expansion budget

This is a **separate budget** from the regular chat call-graph expansion (`expand_hops` over vector seeds, [§2.4](02-architecture.md#24-call-graph-traversal-design)). They serve different purposes and must not cannibalize each other:

| Budget | Applies to | Default | Lives in |
|---|---|---|---|
| Regular expansion | vector seed chunks | `expand_hops=1`, up to ~30% of `C_code` | retrieval/expander.py |
| **Gap-adjacent expansion** | each injected gap's primary chunk | `GAP_GRAPH_HOPS=1`, `GAP_GRAPH_MAX_NODES_PER_GAP=4`, total ≤ `GAP_GRAPH_TOTAL_NODES=8` across all gaps | retrieval/expander.py (gap mode) |

Rules:
- Direction defaults to **callers** (`called_by`) — for gaps, "who depends on this" is usually the actionable direction. Coverage/staleness gaps lean callers; consistency gaps (drift) may also pull the *related* chunk (e.g. the drifted doc) which is already in `GapEvidence.related_chunk_id`.
- Hops default to **1** (immediate neighbors only) — gap context is meant to be a tight, high-signal halo, not a deep trace.
- Capped per-gap (`MAX_NODES_PER_GAP=4`) and in total (`TOTAL_NODES=8`) so injecting 5 gaps can't explode the context with 5 deep subgraphs.
- These expanded nodes are added to the **CODE CONTEXT** (they're real code) but tagged so the prompt can note *"(shown because it calls the untested function above)"*; their citations carry `via="graph"`.
- The gap-adjacent nodes draw from `C_code`'s leftover, never from `C_gap`. If `C_code` is exhausted, gap-adjacent expansion is skipped (the gap is still shown; just without its halo).

### 9.6.3 Example

For the `verify_token` untested gap in example (b), gap-adjacent expansion (callers, 1 hop) pulls `AuthMiddleware.__call__` and `login_user`. The answer becomes: *"`verify_token` has no test — and it's called by `AuthMiddleware.__call__` (every authenticated request) and `login_user`, so it's on the critical path."* That single sentence is the entire value of wiring the gap layer to the call graph.

---

## 9.7 Negative retrieval vs traditional RAG — comparison

What each approach can actually answer. "Traditional RAG" = embed chunks + vector search + stuff top-k into the prompt (the [Overview §1.2](01-project-overview.md#12-the-problem-it-solves) baseline). "ArchIntel" = AST chunks + call graph + gap store + the query-time machinery in this doc.

| Question | Traditional RAG | ArchIntel | Mechanism in ArchIntel |
|---|---|---|---|
| **"What does X do?"** | ✅ Good — presence retrieval is RAG's strength. | ✅ Good — plus exact function boundaries (AST chunk), not a sliced window. | Vector retrieval + AST chunking ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) |
| **"Where is X called?"** | ⚠️ Partial — only finds call sites that happen to embed near the query; misses dissimilar callers; can't enumerate. | ✅ Exact — traverses `called_by` edges. | Call graph ([§2.4](02-architecture.md#24-call-graph-traversal-design)) |
| **"What is missing from X?"** | ❌ Cannot — you can't vector-search for an absence. | ✅ Yes — coverage/consistency gaps surfaced. | Gap store + injection (§9.2/§9.4) |
| **"Is X tested?"** | ❌ Cannot reliably — might retrieve a test if one exists; silence ≠ "no test". | ✅ Definitive — `has_test` from test→code edges. | Call graph `has_test` ([§6.4](06-pipeline-design.md#64-call-graph-construction)) + coverage detector |
| **"Is X documented?"** | ⚠️ Partial — can show a docstring if present; can't assert *absence* of docs. | ✅ Yes — undocumented-public detector. | Coverage detector ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) |
| **"What has changed near X?"** | ❌ No temporal awareness. | ✅ Yes — staleness via commit timestamps; "stale neighborhood". | `last_modified_commit/ts` + staleness detector |
| **"What would break if X changed?"** | ❌ Cannot — no dependency model. | ✅ Approx — `called_by` closure (blast radius) + gaps on dependents. | Call-graph traversal + gap-adjacent expansion (§9.6) |
| **"How does auth work, and is any of it risky?"** | ⚠️ Answers the "how"; blind to "risky". | ✅ Both — factual answer + volunteered gaps on auth chunks. | Adjacency gate (§9.1.4) + injection |
| **"Is concept Z implemented at all?"** | ❌ Returns *something* (nearest chunk) even when Z is absent → confident wrong answer. | ✅ (Phase 9+) flags low-similarity as a likely hole and hedges. | Embedding-hole detection (§9.3) |

**The throughline:** traditional RAG is a *presence* engine — it answers "what's here." ArchIntel adds *relational* answers (call graph) and *absence* answers (negative retrieval), and at query time fuses all three under a budget so the answer covers what exists, what connects, and what's missing — without ever letting absence signals crowd out the code.
