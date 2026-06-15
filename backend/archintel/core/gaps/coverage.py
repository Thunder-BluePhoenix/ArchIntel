"""Coverage detectors (docs/06 §6.5): something exists but lacks what it should have.

untested · undocumented · orphan · no_error_handling.
"""

from __future__ import annotations

import re

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}
_DOCUMENTABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS}
_DOC_MIN_CHARS = 10
_TRY_RE = re.compile(r"\b(try|except|catch|rescue)\b")


def _trivial_doc(doc: str | None) -> bool:
    if not doc:
        return True
    stripped = doc.strip()
    return len(stripped) < _DOC_MIN_CHARS or stripped.lower() in {"todo", "tbd", "fixme"}


class UntestedDetector:
    name = "coverage.untested"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.is_exported and c.type in _CALLABLE and not c.has_test:
                fan = len(c.called_by)
                out.append(RawGap(
                    type=GapType.UNTESTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Public {c.type.value} `{c.name}` has no test",
                    detail=(f"Exported {c.type.value} with fan-in {fan} and no incoming test "
                            f"edge or `test_{c.name}` convention match."),
                    suggestion=f"Add a unit test exercising `{c.symbol_path}`.",
                    confidence=0.9,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class UndocumentedDetector:
    name = "coverage.undocumented"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.is_exported and c.type in _DOCUMENTABLE and _trivial_doc(c.docstring):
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
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if (c.type in _CALLABLE and not c.called_by
                    and not c.is_entrypoint and not c.is_exported):
                out.append(RawGap(
                    type=GapType.ORPHAN,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` may be dead code",
                    detail="No resolved callers, not exported, not an entrypoint — "
                           "possible dead code (or an unresolved dynamic call).",
                    suggestion=f"Confirm `{c.symbol_path}` is reachable; remove if unused.",
                    confidence=0.6,  # heuristic: could be a resolver miss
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
    name = "coverage.unused_import"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if not c.imports:
                continue
            # crude check: each imported name should appear in code beyond the import line
            code_body = "\n".join(
                ln for ln in c.code.splitlines()
                if not ln.strip().startswith(("import ", "from "))
            )
            for imp in c.imports:
                # get the leaf name (e.g. "os.path" → "path", "typing.List" → "List")
                leaf = imp.rsplit(".", 1)[-1].split(" as ")[-1].strip()
                if leaf and leaf not in code_body:
                    out.append(RawGap(
                        type=GapType.UNUSED_IMPORT,
                        primary_chunk_id=c.chunk_id,
                        title=f"`{c.name}` imports `{leaf}` but never uses it",
                        detail=(
                            f"Import `{imp}` is present but `{leaf}`"
                            " does not appear in the function body."
                        ),
                        suggestion=f"Remove the unused import `{imp}` from `{c.symbol_path}`.",
                        confidence=0.55,
                        impact=0.0,
                        churn_factor=ctx.churn_factor(c),
                        evidence=[ctx.evidence_for(c)],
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


class AlwaysPassingTestDetector:
    """Test functions with no assertions pass vacuously — they give false confidence."""

    name = "coverage.always_passing_test"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.TEST:
                continue
            if _ASSERT_RE.search(c.code):
                continue
            out.append(RawGap(
                type=GapType.ALWAYS_PASSING_TEST,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` has no assertions — always passes",
                detail=(
                    f"`{c.symbol_path}` is a test with no assert statements or expectation "
                    "matchers. It passes regardless of what the code under test does."
                ),
                suggestion=(
                    f"Add assertions to `{c.symbol_path}` or mark it `@pytest.mark.skip` "
                    "if it's a scaffold stub not yet written."
                ),
                confidence=0.75,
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
    """Same name imported from two different modules — second silently overrides first."""

    name = "coverage.shadow_import"
    family = GapFamily.COVERAGE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            name_to_src: dict[str, str] = {}
            shadows: list[tuple[str, str, str]] = []

            for m in _SHADOW_FROM_RE.finditer(c.code):
                line = m.group(0)
                src = line.split("import")[0].replace("from", "").strip()
                for part in line.split("import", 1)[1].split(","):
                    leaf = part.strip().split(" as ")[-1].strip()
                    if leaf and leaf in name_to_src and name_to_src[leaf] != src:
                        shadows.append((leaf, name_to_src[leaf], src))
                    if leaf:
                        name_to_src[leaf] = src

            for m in _SHADOW_PLAIN_RE.finditer(c.code):
                mod = m.group(1)
                alias = (m.group(2) or mod).split(".")[0]
                if alias in name_to_src:
                    shadows.append((alias, name_to_src[alias], f"import {mod}"))
                name_to_src[alias] = f"import {mod}"

            for leaf, first, second in shadows[:2]:
                out.append(RawGap(
                    type=GapType.SHADOW_IMPORT,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{leaf}` imported twice in `{c.name}` — second shadows first",
                    detail=(
                        f"`{leaf}` is first bound from `{first}`, then re-imported "
                        f"from `{second}`. The second import silently replaces the first."
                    ),
                    suggestion=(
                        f"Remove the redundant import of `{leaf}` or rename one alias. "
                        "This typically indicates a copy-paste error."
                    ),
                    confidence=0.70,
                    impact=ctx.impact(c),
                    churn_factor=ctx.churn_factor(c),
                    evidence=[ctx.evidence_for(c)],
                ))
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
