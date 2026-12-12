# Real-repo precision benchmark

The seeded-fixture eval (`scripts/eval_gaps.py`) only proves a detector fires on gaps we
planted. This benchmark asks the harder question: **are the findings true on code we didn't
write?**

**Method.** Index a public repo, sample findings per gap type, and label each one
`y` (real gap a maintainer would accept a fix for), `n` (false positive) or `?` (unsure).
Precision gets a Wilson 95% interval. Recall is **not** measured, because real repos have
no list of every gap that exists.

```bash
python scripts/bench_real.py sample https://github.com/pallets/flask --per-type 15
python scripts/bench_real.py score bench/flask.labels.csv bench/requests.labels.csv
```

## Results: the default (core) detector set

| round | repos | findings (flask / requests / httpx) | precision | 95% CI |
|---|---|---|---|---|
| v1 | flask | 1,752 / – / – | **3%** (4/129) | 1–8% |
| v2 | flask, requests, httpx | 107 / 90 / 113 | **9%** (6/68) | 4–18% |
| v3 | flask, requests, httpx | 19 / 24 / 0 | **18%** (6/33) | 9–34% |
| v4 (current) | flask, requests, httpx | 13 / 7 / **0** | **37%** (7/19) | 19–59% |

v4 is the **whole population** (every finding was labeled), not a sample. httpx reporting
zero is the expected result for a repo that enforces 100% coverage and documents its API.

Per detector (v4): `always_passing_test` 1/1, `undocumented` 6/18, `unused_import` 0/0 (1 unsure).

### What each round changed (each fix has a regression test in `backend/tests/unit/test_gaps_precision.py`)

- **v1 → v2:** `unused_import` judged per file, not per function; the symbol resolver
  follows re-exports, assignments and `self.` overrides; docstring-drift stops reading prose
  as parameters; history-based detectors skip shallow clones; keyword heuristics moved to experimental.
- **v2 → v3:**
  - `untested` moved to experimental. Only 3 of 29 findings were real. httpx enforces 100%
    coverage yet got 10 findings, because a static call graph can't follow framework dispatch
    (`client.get()` → `wsgi_app` → `full_dispatch_request`).
  - `security_pattern` moved to experimental (0 of 6 real).
  - The chunker had dropped class-body code after the first method.
  - `shadow_import` misread `import a.b` + `import a.c`.
  - `undocumented` skips `@overload` stubs, property setters, private modules, and names the docs cover.
- **v3 → v4:**
  - `undocumented` walks the full base-class chain to catch external interfaces (e.g. `click.Group`),
    and skips abstract/`...` stubs and short accessors on a documented class.
  - `unused_import` respects `# noqa`.

### Real findings worth acting on

- **flask** `tests/test_helpers.py::TestNoImports::test_name_with_import_error` builds
  `AssertionError(...)` without `raise`, so the test can never fail. Upstream issue/PR draft:
  [upstream/flask-unraised-assertion.md](upstream/flask-unraised-assertion.md).
- **flask** `cli.locate_app`, `sansio.scaffold.setupmethod`,
  `SecureCookieSessionInterface.get_signing_serializer` have no docstring.
- **requests** `utils.super_len`, `RequestEncodingMixin`, `RequestHooksMixin` have no docstring.

### Caveats

- One person labeled every row, and `undocumented` is partly a judgment call. 6 of its
  12 false positives are small `JSONTag` subclasses in one flask file. Spot-check the
  CSVs before quoting numbers.
- One label was corrected after the fact. A requests import marked `# noqa: F401  # reexposed
  for backward compatibility` was first labeled `y`. It is now `n` in every round.
- Three repos is a small sample, so read the CIs and not just the point estimates.
- Experimental detectors (`GAP_EXPERIMENTAL_DETECTORS=1`) are **not** covered by these numbers.
