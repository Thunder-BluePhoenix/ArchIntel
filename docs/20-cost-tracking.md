# 20. Cost Tracking

> Extends the provider abstraction in [Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer), `ChatResponse.usage` in [Data Models §4.6](04-data-models.md#46-chat-models), and the cost-protection caps in [Security §14.6](14-security.md#146-cost-protection). **Phase 2.5** (basic tracking) + **Phase 3** (caps & UI), §20.7.

---

## 20.1 What needs tracking

Every LLM and embedding call costs money (except local Ollama). To control spend, attribute it, and cap it, ArchIntel records cost at the point of every provider call:

| Dimension | Tracked | Why |
|---|---|---|
| **LLM tokens** | prompt + completion tokens, per provider, per model | the dominant cost; varies hugely by model tier |
| **Embedding tokens** | tokens embedded, per provider | indexing cost driver (every chunk is embedded, [§6.3](06-pipeline-design.md#63-embedding-strategy)) |
| **Per repo** | total cost to index; cost per chat session | "what did this repo cost me?" |
| **Per user** (multi-user) | cumulative spend, cap proximity | budgets & abuse prevention ([doc 14 §14.6](14-security.md#146-cost-protection)) |
| **Per operation** | index / chat / embed / gap-detect | which feature spends the most |

Tracking is **provider-agnostic**: it lives in the provider abstraction layer so every provider (Claude/Gemini/Ollama, [§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) is metered uniformly, and the fallback chain records cost against whichever provider actually answered.

---

## 20.2 Cost model per provider

A **pricing table** maps `(provider, model) → (input_cost_per_1M, output_cost_per_1M)` in USD. Prices change; the table is config/data, versioned with an `effective_date`, **not** hardcoded in logic.

> Illustrative rates as of the doc date (2026-06) — **verify against current provider pricing before relying on them**; they are placeholders maintained in `config/pricing.yaml`.

| Provider | Model | Input $/1M tok | Output $/1M tok | Role |
|---|---|---|---|---|
| Claude | `claude-opus-4-8` | ~15.00 | ~75.00 | primary chat (highest quality) |
| Claude | `claude-sonnet` tier | ~3.00 | ~15.00 | default chat / cheaper path |
| Claude | `claude-haiku` tier | ~0.80 | ~4.00 | gap detection, classification (cheap) |
| Gemini | `gemini-pro` tier | ~3.50 | ~10.50 | fallback chat |
| Gemini | `gemini-flash` tier | ~0.30 | ~1.20 | cheap fallback / classification |
| Ollama | any local model | **0.00** | **0.00** | local compute only (no API cost) |
| Embeddings | hosted code embedder | ~0.10–0.13 | n/a | indexing + query embedding |
| Embeddings | local sentence-transformer | **0.00** | n/a | offline / SynapseOS ([doc 22](22-synapseos-memory-module.md)) |

`estimated_cost_usd = (prompt_tokens/1e6)*input_rate + (completion_tokens/1e6)*output_rate` (embeddings use only the input rate). Ollama and local embeddings are `$0.00` (the local compute cost is real but not metered as USD — flagged `local: true`).

### 20.2.1 Pricing table format
```yaml
# config/pricing.yaml — versioned; effective_date lets historical cost_events stay accurate
- provider: claude
  model: claude-opus-4-8
  input_per_1m: 15.00
  output_per_1m: 75.00
  effective_date: 2026-06-01
- provider: ollama
  model: "*"
  input_per_1m: 0.0
  output_per_1m: 0.0
  local: true
```
Historical `cost_events` keep the cost computed **at the time** (stored `estimated_cost_usd`), so a later price change doesn't rewrite history; the table's `effective_date` is used to pick the rate in force when the event occurred for any recomputation.

---

## 20.3 Cost tracking data model

Every provider call appends a `cost_event` (SQLite, alongside the registry/graph/gap stores, [§2.6](02-architecture.md#26-chromadb-collection-schema)):

```sql
cost_events(
  id PK,
  repo_id,            -- the repo this work was for (nullable for non-repo ops)
  user_id,            -- owner (doc 14 §14.3); "local" in single-user mode
  group_id,           -- nullable; set for multi-repo group ops (doc 13)
  provider,           -- claude | gemini | ollama | <embedder>
  model,
  operation,          -- index | chat | embed | gap_detect | diff_chat | graph_query
  prompt_tokens,
  completion_tokens,
  embed_tokens,
  estimated_cost_usd, -- computed at event time from pricing.yaml (§20.2)
  local BOOLEAN,      -- true for Ollama/local embeddings (cost is 0 but volume tracked)
  session_id,         -- nullable; groups chat turns into a session
  created_at,
  INDEX(repo_id, created_at), INDEX(user_id, created_at), INDEX(operation)
)
```

### 20.3.1 Aggregation views
Materialized/queried views for the API and UI:
```sql
cost_by_repo  : repo_id  → SUM(estimated_cost_usd), token totals, op breakdown
cost_by_user  : user_id  → SUM(estimated_cost_usd), current-month total (for caps §20.5)
cost_by_day   : date     → SUM(estimated_cost_usd), by provider/operation
```
These power `/cost/*` (§20.4) and the per-user cap check (§20.5) without scanning raw events each time.

### 20.3.2 Where metering happens
A thin wrapper around `LLMProvider.complete/stream` and `EmbeddingProvider.embed` ([§2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)) records a `cost_event` from the provider's returned `usage` ([Data Models §4.7](04-data-models.md#47-provider-models)). Because it wraps the protocol, **no call site can forget to meter** — it's structural, not per-feature. The cross-cutting tracker item *"Cost tracking events logged for every LLM + embedding call"* ([doc 10](10-phase-tracker.md)) gates this.

---

## 20.4 API extensions

### `GET /cost/summary`
Total spend with breakdowns:
```jsonc
{
  "total_usd": 42.17,
  "period": "2026-06",
  "by_repo":     [ { "repo_id": "a1b2c3", "name": "flask", "usd": 12.40 } ],
  "by_provider": [ { "provider": "claude", "usd": 38.10 },
                   { "provider": "ollama", "usd": 0.0, "local": true } ],
  "by_operation":[ { "operation": "index", "usd": 9.80 },
                   { "operation": "chat",  "usd": 30.20 },
                   { "operation": "gap_detect", "usd": 2.17 } ]
}
```

### `GET /cost/repo/{repo_id}`
Per-repo breakdown: index cost, per-session chat cost, embedding token volume, op split. Owner-scoped ([doc 14 §14.3](14-security.md#143-multi-user-data-isolation)).

### Extended response/status fields
- **`ChatResponse.usage`** ([Data Models §4.6](04-data-models.md#46-chat-models)) gains `estimated_cost_usd` (and `provider_used`/`model_used` already present) — cost is **always visible per answer**, never hidden ([doc 14 §14.6](14-security.md#146-cost-protection)).
- **`RepoStatus`** ([Data Models §4.5](04-data-models.md#45-repo--index-models)) gains `index_cost_usd` — shown on the index-progress UI so a user sees what indexing cost.

---

## 20.5 Cost caps

Caps are enforced **before** incurring cost, returning standard errors ([§5.1](05-api-design.md#51-conventions)):

| Cap | Setting | Enforcement |
|---|---|---|
| **Per-repo indexing cap** | `MAX_INDEX_COST_USD` | At `POST /index-repo`: estimate embedding cost from discovered file/token count ([§6.1 step 2](06-pipeline-design.md#61-ingestion-pipeline-step-by-step)); if `est > cap`, **reject `422`** with the estimate (before any embedding). |
| **Per-user monthly cap** | `MAX_USER_MONTHLY_USD` | Before any billable call, check `cost_by_user.current_month`; if the call would exceed the cap, **`429 rate_limited`** with a cost-cap message. |
| **Warning threshold** | 80% of a cap | At ≥80%, responses include a `cost_warning` field and the UI surfaces a banner — no blocking yet, just a heads-up. |

```
configure (pydantic Settings, Tech Stack §8.1):
  MAX_INDEX_COST_USD       = 5.00      # per repo index
  MAX_USER_MONTHLY_USD     = 50.00     # per user / month (multi-user)
  COST_WARN_FRACTION       = 0.80
```

In single-user/local mode caps default to **unlimited** (the user pays their own provider bill directly); they matter in multi-user/SaaS ([doc 14 §14.7](14-security.md#147-deployment-modes--their-security-profiles)). Ollama/local operations never count against USD caps (`local: true`, cost 0).

---

## 20.6 Cost optimization strategies

Built-in defaults that reduce spend without user effort:

| Strategy | Mechanism | Saving |
|---|---|---|
| **Cheaper model for non-chat ops** | Gap detection, intent classification ([doc 09 §9.1](09-negative-retrieval-deep-dive.md#91-intent-classification)), and NL-graph classification ([doc 19 §19.3](19-nl-graph-queries.md#193-graph-query-intent-classifier)) default to a **haiku/flash tier** — they don't need the best model. Chat answers use the top tier. | large (these run often, on cheap models) |
| **Aggressive embedding cache** | Content-hash-based skip on re-index ([§6.3](06-pipeline-design.md#63-embedding-strategy), [doc 12 §12.3](12-reindex-strategy.md#123-diff-algorithm)) — unchanged/moved chunks are never re-embedded. | re-index cost ∝ diff size, not repo size |
| **Batch embedding calls** | Embed in batches up to `EmbeddingProvider.max_batch` ([§6.3](06-pipeline-design.md#63-embedding-strategy)) to maximize tokens per API round-trip. | fewer requests, better throughput |
| **Summarize-not-truncate large chunks** | For oversized chunks, embed a head+tail composition ([§6.3](06-pipeline-design.md#63-embedding-strategy)); a later option is to LLM-summarize once (cheap tier) and embed the summary instead of truncating — preserves recall without embedding huge bodies. | better recall per embedded token |
| **Gap context budget cap** | Gap injection is capped ([doc 09 §9.2.2](09-negative-retrieval-deep-dive.md#922-maximum-number-of-gaps-injected)) so chat prompts don't bloat. | bounded prompt tokens per chat |

### 20.6.1 Default model tier by operation
| Operation | Default tier | Rationale |
|---|---|---|
| chat answer | opus/sonnet (quality) | user-facing quality matters most |
| gap detection | haiku/flash (cheap) | mostly static + light LLM checks ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) |
| intent / graph classification | haiku/flash | short, structured, high-volume |
| embeddings | code embedder (or local) | fixed per-token cost |
| eval judge ([doc 11 §11.4](11-eval-framework.md#114-answer-quality-metrics-llm-as-judge)) | configurable, run rarely | expensive but infrequent |

This per-operation tiering is the single biggest lever — routing the high-volume cheap operations to cheap models while reserving the top model for the user-facing answer.

---

## 20.7 Phase placement

Split across two phases so cost visibility arrives with the first paid feature and enforcement arrives once features multiply:

- **Phase 2.5 — basic tracking.** After chat lands in [Phase 2](07-phase-plan.md#phase-2): the `cost_events` table, the provider-wrapper metering (§20.3.2), `ChatResponse.usage.estimated_cost_usd`, and `RepoStatus.index_cost_usd`. Cost becomes *visible* as soon as anything bills.
- **Phase 3 — caps & UI.** Alongside [Phase 3](07-phase-plan.md#phase-3) (which adds gap detection — a new cost source): the cap enforcement (§20.5), `/cost/*` endpoints, per-operation model tiering (§20.6.1), and the web cost UI.

Dependencies: provider abstraction ([Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer), [Phase 0](07-phase-plan.md#phase-0)), chat ([Phase 2](07-phase-plan.md#phase-2)). Multi-user caps depend on the auth/user model ([doc 14](14-security.md), [Phase 7+](07-phase-plan.md#phase-7)). Exit criteria added to the [phase tracker (doc 10)](10-phase-tracker.md).
