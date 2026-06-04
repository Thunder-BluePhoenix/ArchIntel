# 24. Contributing and Extension Guide

> How to extend ArchIntel without fighting the architecture. Builds on [Folder Structure §3](03-folder-structure.md), [Architecture §2.1](02-architecture.md#21-system-components), and [Tech Stack §8](08-tech-stack.md). The recurring theme is the **layering rule** ([§24.6](#6-code-standards)): `core/` is a framework-free engine, and the three main extension points plug into it through protocols.

---

## 1. Core extension points

Three things are designed to be added **without touching the engine** — you implement a protocol and register it; nothing else changes:

| Extension | Protocol | Registry | Guide |
|---|---|---|---|
| **New language chunker** | `Chunker` (`chunking/base.py`) | `chunking/registry.py` | [§24.2](#2-how-to-add-a-new-language-chunker) |
| **New gap detector** | `GapDetector` (`gaps/base.py`) | `gaps/runner.py` | [§24.3](#3-how-to-add-a-new-gap-detector) |
| **New LLM/embedding provider** | `LLMProvider`/`EmbeddingProvider` (`providers/base.py`) | `providers/factory.py` | [§24.4](#4-how-to-add-a-new-llm-provider) |

These are the three most common contributions. Each is a complete step-by-step below. A fourth common task — adding an API endpoint — is [§24.5](#5-how-to-add-a-new-api-endpoint).

---

## 2. How to add a new language chunker

Goal: produce canonical `Chunk`s ([Data Models §4.2](04-data-models.md#42-chunk)) for a new language so it participates in retrieval, the call graph, and gaps. Reference implementations: `python_chunker.py` (stdlib `ast`) and `treesitter_chunker.py` ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy)).

### Step 1 — Create the file
`backend/archintel/core/chunking/{language}_chunker.py` (e.g. `go_chunker.py`).

### Step 2 — Implement the `Chunker` protocol
`chunking/base.py` defines:

```python
class Chunker(Protocol):
    language: Language                       # the Language enum value this handles (Data Models §4.1)
    extensions: tuple[str, ...]              # file extensions claimed, e.g. (".go",)

    def can_handle(self, path: str) -> bool:
        """True if this chunker should process `path` (usually extension-based)."""

    def chunk(self, path: str, source: str) -> list[Chunk]:
        """Parse `source` and emit canonical Chunks. MUST:
           - never raise on malformed input — return [] and let the caller log (doc 26 §2d)
           - set type/name/file/language/code/start_line/end_line on every chunk
           - extract docstring, decorators, signature, imports, symbol_path
           - set is_exported, is_entrypoint
           - populate raw_call_sites (pre-resolution call expressions) — REQUIRED for the
             call graph (§6.4); leaving it empty silently disables graph edges for this language
           - mark TEST chunks (path/name/decorator conventions) and DOC chunks
           - apply the oversize fallback for units beyond CHUNK_OVERSIZE_TOKENS (§6.2)
           - leave calls_out/called_by/has_test EMPTY (the graph pass fills them)
        """
```

Contract notes: `chunk_id`/`content_hash` are computed by the pipeline from the fields you set — you don't compute them. Return chunks in source order.

### Step 3 — Register it
In `chunking/registry.py`, add one line to the registry list:

```python
CHUNKERS: list[Chunker] = [
    PythonChunker(),
    TreeSitterChunker(),
    GoChunker(),          # ← add
]
```

Resolution is by `can_handle(path)` in order; first match wins.

### Step 4 — Add the grammar dependency (tree-sitter languages)
If using tree-sitter, add the grammar to `backend/pyproject.toml` (pin it — ABI matters, [§8.1](08-tech-stack.md)):

```toml
dependencies = [
  # ...
  "tree-sitter-go==0.21.*",
]
```

Verify it builds and loads:

```bash
uv sync
uv run python -c "import tree_sitter_go; print('ok')"   # → ok
```

(Stdlib-parser languages like Python need no dependency.)

### Step 5 — Unit tests
In `backend/tests/unit/chunking/test_{language}_chunker.py`. **Minimum required cases:**

| Case | Asserts |
|---|---|
| empty file | returns `[]`, does not raise ([doc 26 §2d](26-failure-modes.md)) |
| single top-level function | one `FUNCTION` chunk, correct `name`/`start_line`/`end_line`/`signature` |
| class with methods | one `CLASS` chunk + one `METHOD` chunk per method, `parent_symbol` set |
| nested functions | inner function emitted with correct `symbol_path` |
| oversize function | hits the fallback; sub-chunks share `symbol_path` ([§6.2](06-pipeline-design.md#62-ast-chunking-strategy)) |
| test-file detection | functions in a test file → `type == TEST` |
| export detection | exported vs non-exported `is_exported` correct |
| call-site extraction | `raw_call_sites` populated for a function that calls another |

### Step 6 — Add a fixture
Add a fixture file/repo under `backend/tests/fixtures/repos/` (or extend `sample-*`) exercising the language, plus golden records if it should be eval-covered ([doc 11 §11.2](11-eval-framework.md#112-golden-dataset-format)).

### Step 7 — Run eval
```bash
make eval
```
Passing looks like: the new language's fixture indexes without warnings, `call_resolution_rate` is in a healthy range ([doc 21 §21.4](21-chunking-quality-metrics.md#214-thresholds-and-warnings)), and retrieval golden records for it meet the baseline gates ([doc 11 §11.6.2](11-eval-framework.md#1162-ci-integration)).

### Checklist — files touched
- [ ] `core/chunking/{language}_chunker.py` (new)
- [ ] `core/chunking/registry.py` (1 line)
- [ ] `backend/pyproject.toml` (grammar dep, if any)
- [ ] `Language` enum in `core/models/chunk.py` (if a new value is needed)
- [ ] `tests/unit/chunking/test_{language}_chunker.py` (new)
- [ ] `tests/fixtures/...` (fixture + optional golden records)

### Common mistakes
- **Forgetting to handle empty/whitespace files** → raises and aborts the job (must return `[]`).
- **Not extracting `raw_call_sites`** → the call graph silently has no edges for this language; `avg_calls_out` near 0 ([doc 21 §21.2.1](21-chunking-quality-metrics.md#212-metrics-definition)) is the symptom.
- **Not detecting `TEST` chunks** → `has_test` is always false → false `UNTESTED` gaps and a wrong health score.

---

## 3. How to add a new gap detector

Goal: emit `Gap`s ([Data Models §4.3](04-data-models.md#43-gap)) for a new kind of absence/inconsistency/staleness. Reference: `gaps/coverage.py`, `consistency.py`, `staleness.py` ([§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)).

### Step 1 — Choose the family
Decide **coverage** (something exists but lacks a thing it should have), **consistency** (two sources disagree), or **staleness** (out of date vs its neighborhood). The family determines which file it lives in and how it's scored ([Architecture §2.3](02-architecture.md#23-negative-retrieval-layer-gap-detection)). If unsure: does it need commit timestamps? → staleness. Does it compare two artifacts? → consistency. Otherwise → coverage.

### Step 2 — Create the file
`backend/archintel/core/gaps/{name}.py` (or add a detector class to the existing family file).

### Step 3 — Implement the `GapDetector` protocol
`gaps/base.py`:

```python
class GapDetector(Protocol):
    name: str                # stable id, e.g. "coverage.untested"
    family: GapFamily
    version: int             # detector_version, bump when logic changes (doc 11 §11.5.1)

    def detect(self, index: RepoIndex) -> list[Gap]:
        """Inspect the assembled index and emit Gaps. MUST:
           - set type/family/severity/primary_chunk_id and the score components
             (type_weight, impact, recency_factor, confidence) — let the scorer combine them
           - set confidence < 1.0 for heuristic detection (NEVER 1.0 unless exact)
           - populate `evidence` with concrete locations (chunk_id, file, line span);
             a gap with no evidence is not actionable
           - be deterministic and side-effect free (idempotent across runs)
        """
```

`RepoIndex` exposes `chunks`, the call graph (`callers_of`/`callees_of`, degrees, centrality), and commit metadata — everything detectors need without touching storage directly.

### Step 4 — Register it
In `gaps/runner.py`, add to the detector list:

```python
DETECTORS: list[GapDetector] = [
    UntestedDetector(), UndocumentedDetector(), OrphanDetector(),
    DocstringDriftDetector(), StaleDocDetector(),
    MyNewDetector(),        # ← add
]
```

### Step 5 — Add the `GapType`
In `core/models/gap.py`, add the enum value under its family ([Data Models §4.1](04-data-models.md#41-enums)):

```python
class GapType(str, Enum):
    # ...
    MY_NEW_GAP = "my_new_gap"
```

### Step 6 — Score mapping
In `gaps/scorer.py`, define the `type_weight` and default `severity` bucketing for the new type ([Architecture §2.3.4](02-architecture.md#234-scoring)):

```python
TYPE_WEIGHTS = { ..., GapType.MY_NEW_GAP: 0.6 }
# severity bucketing inherits the family defaults unless overridden here
```

### Step 7 — Unit tests
Construct a **minimal fake index** rather than indexing a real repo:

```python
def make_index(chunks, edges=()) -> RepoIndex:
    """Build an in-memory RepoIndex from hand-written Chunks + edges for detector tests."""
    # helper lives in tests/unit/gaps/conftest.py
```

Required cases: a positive (a chunk that should trigger the gap → exactly one `Gap` with correct `primary_chunk_id` + evidence), a negative (a similar chunk that should NOT trigger), and a confidence check (heuristic detectors emit `confidence < 1.0`).

### Step 8 — Seed fixtures + recall
Add a known instance of this gap to a fixture's seed manifest ([doc 11 §11.5.3](11-eval-framework.md#1153-seeding-known-gaps-for-recall)) and verify `eval_gaps.py` detects it (recall) without flooding false positives (precision, [doc 11 §11.5](11-eval-framework.md#115-gap-detector-eval)):

```bash
make eval        # check the per-detector P/R/F1 row for your detector
```

### Step 9 — Update the docs
Add the detector to [doc 09](09-negative-retrieval-deep-dive.md) (and its family list in [§6.5](06-pipeline-design.md#65-negative-retrieval-gap-algorithm)) so the negative-retrieval spec stays complete.

### Checklist — files touched
- [ ] `core/gaps/{name}.py` (new or extended)
- [ ] `core/gaps/runner.py` (register)
- [ ] `core/models/gap.py` (`GapType` value)
- [ ] `core/gaps/scorer.py` (`type_weight` + severity)
- [ ] `tests/unit/gaps/test_{name}.py` (new)
- [ ] `tests/fixtures/golden/seeds/*.seeds.json` (seed)
- [ ] `docs/09-negative-retrieval-deep-dive.md` + `docs/06-pipeline-design.md` (§6.5)

### Common mistakes
- **`confidence=1.0` on a heuristic** → it ranks above exact detectors and inflates false positives ([doc 11 §11.5.4](11-eval-framework.md#1154-false-positive-categories--reduction)). Reserve 1.0 for provably-exact detection.
- **Empty `evidence`** → the gap can't be shown in `/repo-gaps` or injected with a location ([doc 09 §9.2.5](09-negative-retrieval-deep-dive.md#925-example-gap-context-prompt-snippet)); always include the affected file + line span.

---

## 4. How to add a new LLM provider

Goal: a new backend for the provider chain ([Architecture §2.5](02-architecture.md#25-multi-provider-llm-abstraction-layer)). Reference: `providers/claude.py`, `gemini.py`, `ollama.py`.

### Step 1 — Create the file
`backend/archintel/core/providers/{name}.py`.

### Step 2 — Implement the `LLMProvider` protocol
`providers/base.py`:

```python
class LLMProvider(Protocol):
    name: str

    def complete(self, messages, *, model, temperature, max_tokens,
                 tools=None) -> Completion:
        """Single-shot completion. On failure, raise the STANDARD error types:
             - RetryableProviderError  → timeout, 5xx, rate-limit (after own backoff);
               the fallback chain advances to the next provider (providers/fallback.py)
             - NonRetryableProviderError → 4xx auth/validation; do NOT advance, surface it
           Do not leak vendor SDK exceptions upward — map them (§ common mistakes)."""

    def stream(self, messages, *, model, temperature, max_tokens,
               tools=None) -> AsyncIterator[CompletionChunk]:
        """Stream deltas. MUST yield CompletionChunk(delta=...) per token and a final
           chunk with done=True (and usage if available). Map mid-stream failures to the
           same standard error types so SSE can recover (doc 26 §3e)."""

    def count_tokens(self, text: str) -> int: ...
    def capabilities(self) -> ProviderCapabilities:   # streaming, tools, context_window, ...
        ...
```

`EmbeddingProvider` is analogous: `embed(texts) -> list[Vector]`, `dimension`, `max_batch` ([§6.3](06-pipeline-design.md#63-embedding-strategy)).

### Step 3 — Add to the fallback chain
`providers/fallback.py` builds the ordered chain; add the provider in the right priority slot:

```python
DEFAULT_CHAIN = ["claude", "gemini", "myprovider", "ollama"]   # ← insert by priority
```

### Step 4 — Config keys
Add to `config.py` `Settings` and `.env.example` ([doc 23 §23.8](23-getting-started.md#238-environment-variables-reference)): `MYPROVIDER_API_KEY`, `MYPROVIDER_MODEL`, etc.

### Step 5 — Register in the factory
`providers/factory.py` maps a provider name → constructor from config:

```python
def build_llm(name: str, settings: Settings) -> LLMProvider:
    return {
        "claude": lambda: ClaudeProvider(settings.anthropic_api_key),
        # ...
        "myprovider": lambda: MyProvider(settings.myprovider_api_key, settings.myprovider_model),
    }[name]()
```

### Step 6 — Unit tests
Mock the SDK responses; assert: `complete` returns a `Completion` with `usage`; `stream` yields deltas then a `done` chunk; a simulated 429 raises `RetryableProviderError`; a 401 raises `NonRetryableProviderError`; `capabilities()` is accurate.

### Step 7 — `/providers` endpoint
Ensure the provider appears in `GET /providers` ([API §5.7](05-api-design.md#57-endpoint-summary)) with its `capabilities()` — usually automatic if registered in the factory, but verify the response includes it.

### Step 8 — Update tech stack
Add the provider (SDK + version + reason) to [doc 08 §8.1](08-tech-stack.md).

### Checklist — files touched
- [ ] `core/providers/{name}.py` (new)
- [ ] `core/providers/fallback.py` (chain)
- [ ] `core/providers/factory.py` (register)
- [ ] `config.py` + `.env.example` (keys)
- [ ] `tests/unit/providers/test_{name}.py` (new)
- [ ] `docs/08-tech-stack.md`

### Common mistakes
- **Streaming not implemented correctly** → the UI hangs or shows the whole answer at once; you must yield incremental `CompletionChunk(delta=...)` and a terminal `done=True`.
- **Not mapping vendor errors** → a raw SDK exception escapes, the fallback chain can't tell retryable from fatal, and it either gives up too early or hammers a dead provider. Always translate to `RetryableProviderError`/`NonRetryableProviderError`.

---

## 5. How to add a new API endpoint

1. **Models** — add request/response Pydantic models to `backend/archintel/core/models/` ([Data Models §4](04-data-models.md)). Keep them in `core` (they're the contract), not in `api/`.
2. **Route** — add `backend/archintel/api/routes_{name}.py` with the route; it validates input and delegates to `core.engine` (no business logic in the route — [layering rule, §24.6](#6-code-standards)).
3. **Mount** — include the router in `main.py` (`app.include_router(...)`).
4. **Regenerate types** — `make gen-types` rebuilds `shared/schema/openapi.json` from FastAPI…
5. …and the same target continues to regenerate `shared/ts` types consumed by web + extension.
6. **Integration tests** — add `backend/tests/integration/test_{name}.py` exercising the endpoint against a fixture repo.
7. **Docs** — update [API Design §5](05-api-design.md) with the request/response shapes and errors. (And define a performance target, [doc 27](27-performance.md), per the cross-cutting checklist.)

---

## 6. Code standards

| Standard | Rule | Enforced by |
|---|---|---|
| **Type annotations** | required on all public functions/methods | `make typecheck` (mypy strict on `core/`) |
| **Docstrings** | required on all public functions in `core/` | review + ruff `D` rules |
| **Lint/format** | ruff lint + format clean | `make lint` / `make format` |
| **Static types** | mypy **strict** on `core/` (looser elsewhere) | `make typecheck` |
| **Test coverage** | each `core/` module ≥ 80% line coverage; new detectors/chunkers/providers must ship tests | `pytest --cov`, CI gate |

### The layering rule
`core/` is the framework-free engine. It **must not import** `fastapi`, anything under `api/`, `jobs/`, `web/`, or any web framework. Clients (`api/`, `cli/`, the SynapseOS adapter [doc 22](22-synapseos-memory-module.md)) depend on `core`; `core` depends on nothing client-specific ([Folder Structure §3](03-folder-structure.md)).

**Enforced by `import-linter`** (config in `pyproject.toml`), run in CI and via `make lint`:

```toml
[tool.importlinter]
root_package = "archintel"

[[tool.importlinter.contracts]]
name = "core is framework-free"
type = "forbidden"
source_modules = ["archintel.core"]
forbidden_modules = ["fastapi", "archintel.api", "archintel.jobs", "starlette", "uvicorn"]
```

A violating import fails CI — this is the mechanism that keeps the CLI in-process mode and the SynapseOS adapter thin.

---

## 7. Commit and PR conventions

- **Commit messages — Conventional Commits:** `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:` (optionally scoped: `feat(chunking): add go chunker`).
- **Branch naming:** `phase-N/short-description` (e.g. `phase-3/gap-scorer`, `phase-1/go-chunker`).
- **PR checklist (must all be true to merge):**
  - [ ] `make test` passes (unit + integration).
  - [ ] `make typecheck` + `make lint` pass (incl. the import-linter layering contract).
  - [ ] Types regenerated (`make gen-types`) if any API/model changed — type-drift check green.
  - [ ] Docs updated if the API changed ([§5](05-api-design.md)), a prompt changed ([doc 25](25-prompt-library.md)), or behavior diverged from a spec.
  - [ ] Eval baselines updated if retrieval/gaps/chunking changed ([doc 11 §11.6](11-eval-framework.md#116-regression-tracking)).
  - [ ] Phase tracker updated ([§24.8](#8-adding-to-the-phase-tracker)).

---

## 8. Adding to the phase tracker

[doc 10 — phase tracker](10-phase-tracker.md) is the live execution state. Update it:

- **When:** on starting a phase (flip status to 🔄, set Start date), on completing tasks (check boxes), on completing a phase (status ✅, End date), and whenever a decision/risk/blocker arises.
- **BLOCKERS / NOTES:** free-text — record current blockers, decisions that deviate from the docs (also add a row to the Decision Log), and links to relevant commits/PRs. This section is **manual** and is never overwritten by automation.
- **PHASE METRICS:** files created, tests written/passing, chunks indexed (for indexing phases), and any benchmark numbers ([doc 27](27-performance.md)). The **counts** here are auto-fillable.
- **When to run `scripts/tracker.py`:** after running tests (it reads pytest's JSON report and the filesystem to refresh test/file counts, the progress bar, and the timestamp) and at every phase completion (cross-cutting checklist). Run `make tracker` (or `python scripts/tracker.py --dry-run` to preview). It **preserves** all manual content — BLOCKERS/NOTES, the Decision Log, and manually-checked boxes — updating only the auto-generated fields between the `<!-- AUTO-GENERATED -->` markers. See the script's contract in [doc 10](10-phase-tracker.md) and `scripts/tracker.py` itself.
