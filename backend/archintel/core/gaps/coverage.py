"""Coverage detectors (docs/06 §6.5): something exists but lacks what it should have.

untested · undocumented · orphan · no_error_handling.
"""

from __future__ import annotations

import ast
import re
from collections import defaultdict

from archintel.core.gaps.base import (
    _IDENT_RE,
    GapContext,
    RawGap,
    is_dunder,
    is_library_code,
    is_test_file,
)
from archintel.core.graph.symbols import short_name
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}
_DOCUMENTABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS}
_DOC_MIN_CHARS = 10
_TRY_RE = re.compile(r"\b(try|except|catch|rescue)\b")


_ABSTRACT_RE = re.compile(r"raise\s+NotImplementedError|@abstractmethod|\.\.\.\s*$")


def _is_abstract(code: str) -> bool:
    body = [ln for ln in code.splitlines()[1:] if ln.strip() and not ln.strip().startswith("#")]
    return bool(_ABSTRACT_RE.search(code)) and len(body) <= 8


def _inherited_doc(ctx: GapContext, c) -> bool:
    """True if `c` overrides a same-named method on a repo base class that has a docstring
    (Sphinx/IDEs inherit it, so an override without one isn't a documentation gap)."""
    if c.type is not ChunkType.METHOD or not c.parent_symbol:
        return False
    parent = next((x for x in ctx.chunks if x.symbol_path == c.parent_symbol), None)
    if parent is None:
        return False
    mname = short_name(c.symbol_path)
    for base_ref in parent.base_classes:
        base_short = short_name(base_ref)
        for x in ctx.chunks:
            if (x.type is ChunkType.METHOD and x.parent_symbol
                    and short_name(x.parent_symbol) == base_short
                    and short_name(x.symbol_path) == mname and not _trivial_doc(x.docstring)):
                return True
    return False


def _trivial_doc(doc: str | None) -> bool:
    if not doc:
        return True
    stripped = doc.strip()
    return len(stripped) < _DOC_MIN_CHARS or stripped.lower() in {"todo", "tbd", "fixme"}


class UntestedDetector:
    name = "coverage.untested"
    family = GapFamily.COVERAGE
    version = 2

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if (c.is_exported and c.type in _CALLABLE and is_library_code(c)
                    and not is_dunder(c.name) and not _is_abstract(c.code)
                    and not ctx.is_tested(c)):
                fan = len(c.called_by)
                out.append(RawGap(
                    type=GapType.UNTESTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Public {c.type.value} `{c.name}` has no test",
                    detail=(f"Exported {c.type.value} with fan-in {fan}: no test calls it "
                            f"(directly or transitively), no `test_{c.name}`, and no test "
                            "file mentions it."),
                    suggestion=f"Add a unit test exercising `{c.symbol_path}`.",
                    confidence=0.9,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


_NO_DOC_DECORATORS = ("overload", ".setter", ".deleter")


def _private_module(path: str) -> bool:
    """`pkg/_utils.py`, `pkg/_impl/x.py`: an underscore path segment marks internal code."""
    return any(seg.startswith("_") and not is_dunder(seg.removesuffix(".py"))
               for seg in path.split("/"))


def _overrides_external_base(ctx: GapContext, c) -> bool:
    """A method of a class that subclasses something defined outside the repo (jinja's
    BaseLoader, http.cookiejar.CookieJar, ...): the method most likely implements that
    base's documented interface, so its docstring lives upstream."""
    if c.type is not ChunkType.METHOD or not c.parent_symbol:
        return False
    parent = next((x for x in ctx.chunks if x.symbol_path == c.parent_symbol), None)
    if parent is None:
        return False
    # Walk in-repo ancestors (FlaskGroup -> AppGroup -> click.Group): any external base counts.
    classes = {x.name: x for x in ctx.chunks if x.type is ChunkType.CLASS}
    seen: set[str] = set()
    stack = list(parent.base_classes)
    while stack:
        b = short_name(stack.pop())
        if b in seen or b in ("object", "Generic", "Protocol", "ABC"):
            continue
        seen.add(b)
        if b not in classes:
            return True
        stack.extend(classes[b].base_classes)
    return False


def _body_statements(code: str) -> list[ast.stmt] | None:
    """Statements of the first def in `code` (docstring excluded), or None if unparsable."""
    import textwrap

    try:
        tree = ast.parse(textwrap.dedent(code))
    except SyntaxError:
        return None
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))),
              None)
    if fn is None:
        return None
    return [n for n in fn.body
            if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str))]


def _is_stub(body: list[ast.stmt]) -> bool:
    """`...` / `pass` / `raise NotImplementedError`: an abstract or type-only declaration."""
    if len(body) != 1:
        return False
    n = body[0]
    if isinstance(n, ast.Pass) or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                                   and n.value.value is Ellipsis):
        return True
    if isinstance(n, ast.Raise) and n.exc is not None:
        exc = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
        return getattr(exc, "id", "") == "NotImplementedError"
    return False


class UndocumentedDetector:
    """Public library symbol with no docstring and no mention in the project's docs.

    Not a gap: `@overload` stubs (the implementation carries the doc), property
    setters/deleters (the getter does), overrides of a documented in-repo base or of an
    out-of-repo base, code in private (`_x`) modules unless re-exported from a package
    `__init__`, and classes/functions the prose docs (.md/.rst) already describe.
    """

    name = "coverage.undocumented"
    family = GapFamily.COVERAGE
    version = 3

    def detect(self, ctx: GapContext) -> list[RawGap]:
        reexported: set[str] = set()
        for c in ctx.chunks:
            if c.type is ChunkType.MODULE and c.file.endswith("__init__.py"):
                reexported |= ctx.idents[c.chunk_id]
        out: list[RawGap] = []
        for c in ctx.chunks:
            if not (c.is_exported and c.type in _DOCUMENTABLE and is_library_code(c)
                    and not is_dunder(c.name) and _trivial_doc(c.docstring)):
                continue
            if any(d.split("(")[0].endswith(_NO_DOC_DECORATORS) for d in c.decorators):
                continue
            if c.type is not ChunkType.CLASS:
                body = _body_statements(c.code)
                if body is not None and _is_stub(body):
                    continue  # abstract/type-only declaration; the implementation documents it
                if body is not None and c.type is ChunkType.METHOD and len(body) <= 2:
                    parent = next((x for x in ctx.chunks if x.symbol_path == c.parent_symbol),
                                  None)
                    if parent is not None and not _trivial_doc(parent.docstring):
                        continue  # short accessor on a documented class
            if _private_module(c.file):
                top = (short_name(c.parent_symbol or "") if c.type is ChunkType.METHOD
                       else c.name)
                if top not in reexported:
                    continue
            if c.type is not ChunkType.METHOD and any(
                    o.type is ChunkType.DOC for o in ctx.referencing_chunks(c, include_docs=True)):
                continue
            if not (_inherited_doc(ctx, c) or _overrides_external_base(ctx, c)):
                out.append(RawGap(
                    type=GapType.UNDOCUMENTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Public {c.type.value} `{c.name}` is undocumented",
                    detail=f"Exported {c.type.value} with no (or trivial) docstring.",
                    suggestion=f"Add a docstring describing `{c.name}`'s purpose and params.",
                    confidence=0.85,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class OrphanDetector:
    name = "coverage.orphan"
    family = GapFamily.COVERAGE
    version = 2

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if (c.type in _CALLABLE and not c.called_by
                    and not c.is_entrypoint and not c.is_exported
                    and not is_dunder(c.name) and not c.decorators
                    and not ctx.referencing_chunks(c)):
                out.append(RawGap(
                    type=GapType.ORPHAN,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` may be dead code",
                    detail="Not exported, not an entrypoint, not decorated, and its name "
                           "appears nowhere else in the repo — likely dead code (unless "
                           "invoked via getattr/string lookup).",
                    suggestion=f"Confirm `{c.symbol_path}` is reachable; remove if unused.",
                    confidence=0.75,  # name-reference check rules out most resolver misses
                    impact=0.0,
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class NoErrorHandlingDetector:
    name = "coverage.no_error_handling"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type in _CALLABLE and c.external_calls and not _TRY_RE.search(c.code):
                io = ", ".join(c.external_calls[:3])
                out.append(RawGap(
                    type=GapType.NO_ERROR_HANDLING,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` does I/O without error handling",
                    detail=f"Performs I/O-looking calls ({io}) with no try/except in scope.",
                    suggestion="Wrap the I/O in error handling or document why it can't fail.",
                    confidence=0.5,  # heuristic
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


_RATE_LIMIT_RE = re.compile(
    r'@\w*(rate_limit|throttle|ratelimit|limiter)\w*\s*[\(\n]', re.IGNORECASE
)
_ROUTE_DECO_RE = re.compile(
    r'@\w+\.(get|post|put|delete|patch)\s*\(', re.IGNORECASE
)
_FASTAPI_ROUTE_RE = re.compile(
    r'@router\.(get|post|put|delete|patch)\s*\(', re.IGNORECASE
)
_DB_WRITE_RE = re.compile(
    r'\.(execute\s*\(\s*["\']?\s*(INSERT|UPDATE|DELETE)|add\s*\(|delete\s*\(|commit\s*\()',
    re.IGNORECASE,
)
_TXN_RE = re.compile(
    r'(with\s+\w+.*?:\s|session\.begin\s*\(|db\.begin\s*\(|BEGIN\b|transaction\s*\()',
    re.IGNORECASE,
)
_FLAG_ASSIGN_RE = re.compile(
    r'\b([A-Z_]{3,}(?:_ENABLED|_FLAG|_FEATURE|_ACTIVE))\s*=\s*(True|False|0|1)\b'
)
_ENV_GET_RE = re.compile(r'os\.getenv\s*\(\s*["\']([A-Z_][A-Z0-9_]+)["\']')
_IMPORT_RE = re.compile(r'^(?:import\s+(\S+)|from\s+\S+\s+import\s+(.+))$', re.MULTILINE)


class RateLimitDetector:
    name = "coverage.rate_limit_missing"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            is_route = bool(_ROUTE_DECO_RE.search(c.code) or _FASTAPI_ROUTE_RE.search(c.code))
            if not is_route:
                continue
            if _RATE_LIMIT_RE.search(c.code):
                continue
            out.append(RawGap(
                type=GapType.RATE_LIMIT_MISSING,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` route has no rate limiting",
                detail=(
                    "Public endpoint with no rate-limit decorator"
                    " — susceptible to abuse and DoS."
                ),
                suggestion=(
                    f"Add a rate-limit decorator to `{c.symbol_path}` "
                    "(e.g. slowapi, flask-limiter, or a custom middleware)."
                ),
                confidence=0.60,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


class MissingRollbackDetector:
    name = "coverage.missing_rollback"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            if not _DB_WRITE_RE.search(c.code):
                continue
            if _TXN_RE.search(c.code) or _TRY_RE.search(c.code):
                continue
            out.append(RawGap(
                type=GapType.MISSING_ROLLBACK,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` writes to DB without transaction or error handling",
                detail=(
                    "DB write operation detected outside a transaction context"
                    " and without try/except."
                ),
                suggestion=(
                    f"Wrap the writes in `{c.symbol_path}` in a transaction block "
                    "so partial failures are rolled back automatically."
                ),
                confidence=0.55,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


class FeatureFlagDeadDetector:
    name = "coverage.feature_flag_dead"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """Flags that are hardcoded to one value everywhere in the repo."""
        # Collect all flag assignments across chunks
        flag_values: dict[str, set[str]] = {}
        flag_chunk: dict[str, str] = {}
        for c in ctx.chunks:
            for m in _FLAG_ASSIGN_RE.finditer(c.code):
                name, val = m.group(1), m.group(2)
                flag_values.setdefault(name, set()).add(val)
                flag_chunk.setdefault(name, c.chunk_id)

        out: list[RawGap] = []
        for flag_name, vals in flag_values.items():
            if len(vals) != 1:
                continue  # multiple values seen → active flag
            cid = flag_chunk[flag_name]
            chunk = ctx.by_id.get(cid)
            if chunk is None:
                continue
            val = next(iter(vals))
            out.append(RawGap(
                type=GapType.FEATURE_FLAG_DEAD,
                primary_chunk_id=cid,
                title=f"Feature flag `{flag_name}` is hardcoded to `{val}`",
                detail=(
                    f"`{flag_name}` always evaluates to `{val}`"
                    " — the other branch is dead code."
                ),
                suggestion=(
                    f"Remove `{flag_name}` and its dead branch,"
                    " or make it runtime-configurable."
                ),
                confidence=0.65,
                impact=ctx.impact(chunk),
                churn_factor=ctx.churn_factor(chunk),
                evidence=[ctx.evidence_for(chunk)],
            ))
        return out


class UnusedImportDetector:
    """A module-level import whose bound name is never mentioned anywhere else in its file.

    Python only, judged per *file* (not per function). Skips `__future__` directives,
    `__init__.py` re-export hubs, explicit re-exports (`import x as x`), and names listed in
    `__all__` (any mention — strings included — counts as a use, biasing toward precision).
    """

    name = "coverage.unused_import"
    family = GapFamily.COVERAGE
    version = 3

    def detect(self, ctx: GapContext) -> list[RawGap]:
        by_file: dict[str, list] = defaultdict(list)
        for c in ctx.chunks:
            if c.language.value == "python":
                by_file[c.file].append(c)

        out: list[RawGap] = []
        for path, chunks in by_file.items():
            if path.endswith("__init__.py"):
                continue
            module = next((c for c in chunks if c.type is ChunkType.MODULE), None)
            if module is None:
                continue
            try:
                tree = ast.parse(module.code)
            except SyntaxError:
                continue
            bound: dict[str, str] = {}  # bound name → import text
            import_lines: set[int] = set()
            for node in tree.body:
                if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                    import_lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
                    continue
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    span = range(node.lineno, (node.end_lineno or node.lineno) + 1)
                    import_lines.update(span)
                    src_lines = module.code.splitlines()
                    if any("noqa" in src_lines[i - 1] for i in span if i <= len(src_lines)):
                        continue  # author marked it intentional with a noqa comment
                    for a in node.names:
                        if a.name == "*" or (a.asname and a.asname == a.name.split(".")[-1]):
                            continue  # star import / explicit re-export
                        nm = a.asname or a.name.split(".")[0]
                        bound[nm] = ast.unparse(node)
            if not bound:
                continue
            mod_lines = module.code.splitlines()
            used: set[str] = set(_IDENT_RE.findall("\n".join(
                ln for i, ln in enumerate(mod_lines, 1) if i not in import_lines)))
            for c in chunks:
                if c.chunk_id != module.chunk_id:
                    used |= ctx.idents[c.chunk_id]
            for nm, text in sorted(bound.items()):
                if nm in used:
                    continue
                out.append(RawGap(
                    type=GapType.UNUSED_IMPORT,
                    primary_chunk_id=module.chunk_id,
                    title=f"`{path}` imports `{nm}` but never uses it",
                    detail=f"`{text}` binds `{nm}`, which is not referenced anywhere else in "
                           "the file (code, strings, or `__all__`).",
                    suggestion=f"Remove `{text}` from `{path}`.",
                    confidence=0.85,
                    impact=0.0,
                    churn_factor=ctx.churn_factor(module),
                    evidence=[ctx.evidence_for(module)],
                ))
        return out


_ASSERT_RE = re.compile(
    r'\b(assert\b|assertEqual|assertTrue|assertFalse|assertRaises|assertIn|'
    r'assertIsNone|assertIsNotNone|pytest\.raises|should\.|expect\(|'
    r'toBe\(|toEqual\(|toThrow\()',
)
_CONFIG_KEY_RE = re.compile(
    r'\b([A-Z][A-Z0-9_]*(?:_KEY|_SECRET|_TOKEN|_URL|_HOST|_PORT|_CONFIG|_SETTING)[A-Z0-9_]*)\s*='
    r'\s*["\'][^"\']+["\']',
)
_SHADOW_FROM_RE = re.compile(r'^from\s+\S+\s+import\s+(.+)$', re.MULTILINE)
_SHADOW_PLAIN_RE = re.compile(r'^import\s+(\S+)(?:\s+as\s+(\S+))?$', re.MULTILINE)


_FAIL_CALLS = {"fail", "skip", "xfail"}  # pytest.fail(...) etc.


def _cannot_fail(code: str) -> str | None:
    """Return why a test body can never fail, or None if it can.

    A test with no `assert` can still fail by raising, so "no assertions" alone is not
    "always passes". We only claim it when: an exception/assertion is *constructed but not
    raised*; every statement is inside a `try` whose handlers swallow (no raise/fail); or the
    body is empty.
    """
    import textwrap

    try:
        tree = ast.parse(textwrap.dedent(code))
    except SyntaxError:
        return None
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))),
              None)
    if fn is None:
        return None
    for node in ast.walk(fn):
        if isinstance(node, (ast.Assert, ast.Raise)):
            return None
        if isinstance(node, ast.Call):
            f = node.func
            nm = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if nm in _FAIL_CALLS or nm.startswith("assert") or nm == "raises":
                return None
    body = [n for n in fn.body
            if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    if not body or all(isinstance(n, ast.Pass) or (isinstance(n, ast.Expr)
                       and isinstance(n.value, ast.Constant)) for n in body):
        return "its body is empty"
    for node in ast.walk(fn):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            fname = getattr(node.value.func, "id", "")
            if fname.endswith(("Error", "Exception")):
                return f"`{fname}(...)` is constructed but never raised"
    if all(isinstance(n, ast.Try) and n.handlers for n in body):
        return "every statement is inside a try whose except handlers swallow the failure"
    return None


class AlwaysPassingTestDetector:
    """Tests that cannot fail — they give false confidence."""

    name = "coverage.always_passing_test"
    family = GapFamily.COVERAGE
    version = 3

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.TEST or not is_test_file(c.file):
                continue
            if c.language.value != "python" or not c.name.startswith("test"):
                continue
            if any("fixture" in d for d in c.decorators):
                continue
            why = _cannot_fail(c.code)
            if why is None:
                continue
            out.append(RawGap(
                type=GapType.ALWAYS_PASSING_TEST,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` can never fail",
                detail=f"`{c.symbol_path}` has no assertion and {why}, so it passes "
                       "regardless of what the code under test does.",
                suggestion=f"Make `{c.symbol_path}` assert (or `raise`) on the behaviour "
                           "it is meant to check.",
                confidence=0.9,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


class UnreadConfigKeyDetector:
    """Config/settings constants defined but never referenced anywhere in the codebase."""

    name = "coverage.unread_config_key"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        const_chunk: dict[str, str] = {}
        for c in ctx.chunks:
            for m in _CONFIG_KEY_RE.finditer(c.code):
                const_chunk.setdefault(m.group(1), c.chunk_id)

        if not const_chunk:
            return []

        # Body text across all chunks excluding the definition lines
        all_body = " ".join(
            " ".join(
                ln for ln in c.code.splitlines()
                if not _CONFIG_KEY_RE.search(ln)
            )
            for c in ctx.chunks
        )

        out: list[RawGap] = []
        for const_name, cid in const_chunk.items():
            if const_name in all_body:
                continue
            chunk = ctx.by_id.get(cid)
            if chunk is None:
                continue
            out.append(RawGap(
                type=GapType.UNREAD_CONFIG_KEY,
                primary_chunk_id=cid,
                title=f"Config constant `{const_name}` is never read",
                detail=(
                    f"`{const_name}` is defined in `{chunk.file}` but does not appear "
                    "to be referenced anywhere else in the codebase."
                ),
                suggestion=(
                    f"Remove `{const_name}` if obsolete, or wire it into the code "
                    "that should be consuming it."
                ),
                confidence=0.60,
                impact=0.0,
                churn_factor=ctx.churn_factor(chunk),
                evidence=[ctx.evidence_for(chunk)],
            ))
        return out


class ShadowImportDetector:
    """Same name bound by two unconditional top-level imports from different sources — the
    second silently replaces the first. Imports inside try/if (compat fallbacks) are ignored."""

    name = "coverage.shadow_import"
    family = GapFamily.COVERAGE
    version = 3

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.MODULE or c.language.value != "python":
                continue
            try:
                tree = ast.parse(c.code)
            except SyntaxError:
                continue
            bound: dict[str, str] = {}
            for node in tree.body:
                if not isinstance(node, (ast.Import, ast.ImportFrom)):
                    continue
                src = node.module or "." if isinstance(node, ast.ImportFrom) else ""
                for a in node.names:
                    if a.name == "*":
                        continue
                    nm = a.asname or a.name.split(".")[0]
                    if src:
                        origin = f"{src}.{a.name}"
                    else:
                        # `import a.b` and `import a.c` both bind the package `a` itself:
                        # the same object, so neither shadows the other.
                        origin = a.name if a.asname else nm
                    if nm in bound and bound[nm] != origin:
                        out.append(RawGap(
                            type=GapType.SHADOW_IMPORT,
                            primary_chunk_id=c.chunk_id,
                            title=f"`{nm}` imported twice in `{c.file}` — second shadows first",
                            detail=f"`{nm}` is bound from `{bound[nm]}`, then rebound from "
                                   f"`{origin}`; the first import is silently replaced.",
                            suggestion=f"Remove one import of `{nm}` or alias it.",
                            confidence=0.85,
                            impact=ctx.impact(c),
                            churn_factor=ctx.churn_factor(c),
                            evidence=[ctx.evidence_for(c)],
                        ))
                    bound[nm] = origin
        return out


def detectors() -> list:
    return [
        UntestedDetector(),
        UndocumentedDetector(),
        OrphanDetector(),
        NoErrorHandlingDetector(),
        RateLimitDetector(),
        MissingRollbackDetector(),
        FeatureFlagDeadDetector(),
        UnusedImportDetector(),
        AlwaysPassingTestDetector(),
        UnreadConfigKeyDetector(),
        ShadowImportDetector(),
    ]
