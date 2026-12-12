# Upstream fix: flask test that can never fail

**Found by:** ArchIntel `always_passing_test` detector, in the real-repo benchmark
([bench/README.md](../README.md), `bench/flask.labels.csv`). Flask commit checked: `49943b5a`.

**Status:** drafted, not yet filed. Flask asks for an issue before a code PR (see their
`.github/pull_request_template.md`), so file the issue first, then the PR that says `fixes #N`.

---

## Before you file

1. Search once more for duplicates: <https://github.com/pallets/flask/issues?q=test_name_with_import_error>.
   Issue #3566 ("1.1.2: test suite is failing", closed 2020) came up in a search and looks
   unrelated. Glance at it.
2. Fork `pallets/flask`, branch from `main`, apply the patch below.
3. Show that the patch does what it claims (the maintainers will ask). Run these in your fork:

   ```bash
   pip install -e . -r requirements/tests.txt
   pytest tests/test_helpers.py::TestNoImports -q          # passes with the fix

   # Prove the test can now fail: make Flask import the module, and the test must go red.
   # Temporarily add `__import__(import_name)` as the first line of get_root_path() in
   # src/flask/helpers.py, then:
   pytest tests/test_helpers.py::TestNoImports -q          # must FAIL with the fix
   git stash -- tests/test_helpers.py
   pytest tests/test_helpers.py::TestNoImports -q          # PASSES without the fix (the bug)
   git checkout src/flask/helpers.py && git stash pop
   ```

   Before filing, paste the real output of those three runs into the issue. I did not run
   flask's test suite in this session.

---

## Issue

**Title:** `TestNoImports.test_name_with_import_error` can never fail

**Body:**

> `tests/test_helpers.py::TestNoImports::test_name_with_import_error` is meant to fail if
> `Flask(import_name)` imports the module named by `import_name`. However, its failure branch
> builds an exception without raising it:
>
> ```python
> def test_name_with_import_error(self, modules_tmp_path):
>     (modules_tmp_path / "importerror.py").write_text("raise NotImplementedError()")
>     try:
>         flask.Flask("importerror")
>     except NotImplementedError:
>         AssertionError("Flask(import_name) is importing import_name.")
> ```
>
> If `Flask()` ever started importing `import_name`, the `NotImplementedError` would be caught,
> an `AssertionError` would be created and discarded, and the test would still pass.
>
> It was introduced in b46f5942 ("address flake8 issues", 2019). That commit replaced
> `assert False, "..."` (flake8-bugbear B011) with `AssertionError("...")`, but without `raise`.
> The original test (26a9c207, 2012) did fail as intended.
>
> I checked it locally by temporarily adding `__import__(import_name)` to `get_root_path()`.
> The test still passes on `main`, and it fails once `raise` is added. *(paste output)*
>
> The fix is to add `raise`. Happy to send the PR.

---

## Pull request

**Title:** Raise the assertion in `test_name_with_import_error`

**Body (fills Flask's PR template):**

> `test_name_with_import_error` constructed `AssertionError(...)` without raising it, so it
> passed even when `Flask(import_name)` imported the module. That made the regression
> guard a no-op since b46f5942. This adds the missing `raise`, which restores the
> behaviour of the original `assert False` from 26a9c207.
>
> Verified by temporarily making `get_root_path()` import the module. The test passes before
> this change and fails after it. Without that temporary change, the test passes.
>
> fixes #<issue number>

The change is test-only, so there are no docs, `CHANGES.rst` entry or `versionchanged`
updates. If a maintainer wants a changelog line anyway, add it as asked.

**Patch:**

```diff
diff --git a/tests/test_helpers.py b/tests/test_helpers.py
--- a/tests/test_helpers.py
+++ b/tests/test_helpers.py
@@ -222,7 +222,7 @@ class TestNoImports:
         try:
             flask.Flask("importerror")
         except NotImplementedError:
-            AssertionError("Flask(import_name) is importing import_name.")
+            raise AssertionError("Flask(import_name) is importing import_name.")
```

**Commit message:**

```
raise assertion in test_name_with_import_error

The flake8 cleanup in b46f5942 replaced `assert False` with a bare
`AssertionError(...)` expression, so the test could never fail.
```

---

## How to talk about it

"I benchmarked my gap detector on flask, requests and httpx and labeled every finding. One
was a flask test that had silently been a no-op since a 2019 lint cleanup: it built an
AssertionError without raising it. I reported it upstream with a one-line fix." Add the
issue/PR link once it's filed. Keep it at that: it's a small fix, and that's fine. The
point is that the finding was real, verified, and missed by humans and linters for years.
