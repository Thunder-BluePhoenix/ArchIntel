"""Optimization detectors — structural quality issues (layer 5 of intelligence stack).

These go beyond "what's missing" (coverage) to "what should change" — actionable improvements
to specific functions, APIs, and modules based on static analysis over the chunk + call graph.

Detectors:
  GodFunctionDetector     — functions too long/complex to reason about safely
  NPlus1Detector          — loop + DB/HTTP call pattern (likely N+1 query)
  SecurityPatternDetector — string-concat SQL, hardcoded secrets, MD5/SHA1, bare except
  SyncInAsyncDetector     — blocking stdlib calls inside async functions
  MissingPaginationDetector — list endpoints returning potentially unbounded results
"""

from __future__ import annotations

import re

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}

# ── GodFunctionDetector ──────────────────────────────────────────────────────

_GOD_LINE_THRESHOLD = 80
_GOD_PARAM_RE = re.compile(r"def \w+\s*\(([^)]*)\)")


def _param_count(code: str) -> int:
    m = _GOD_PARAM_RE.search(code)
    if not m:
        return 0
    params = [p.strip() for p in m.group(1).split(",") if p.strip() and p.strip() != "self"]
    return len(params)


class GodFunctionDetector:
    name = "optimization.god_function"
    family = GapFamily.OPTIMIZATION
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            lines = ctx.line_count(c)
            params = _param_count(c.code)
            if lines < _GOD_LINE_THRESHOLD and params < 7:
                continue
            reasons = []
            if lines >= _GOD_LINE_THRESHOLD:
                reasons.append(f"{lines} lines")
            if params >= 7:
                reasons.append(f"{params} parameters")
            fan_in = len(c.called_by)
            detail = (
                f"Function has {', '.join(reasons)} — difficult to test, reason about, "
                f"and maintain safely. {fan_in} callers depend on it."
            )
            out.append(RawGap(
                type=GapType.GOD_FUNCTION,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` is too large ({', '.join(reasons)})",
                detail=detail,
                suggestion=(
                    f"Break `{c.symbol_path}` into smaller single-responsibility functions. "
                    "Extract logical sub-steps or use the Extract Method pattern."
                ),
                confidence=0.85,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


# ── NPlus1Detector ────────────────────────────────────────────────────────────

# Looks for a loop body that contains a DB/HTTP call — classic N+1 pattern.
_LOOP_RE = re.compile(r"\b(for|while)\b", re.MULTILINE)
_DB_CALL_RE = re.compile(
    r"\b(\.query\(|\.filter\(|\.get\(|\.find\(|\.execute\(|\.fetchone\(|\.fetchall\(|"
    r"requests\.(get|post|put|delete|patch)\(|httpx\.(get|post|put|delete|patch)\(|"
    r"cursor\.execute\(|session\.query\(|db\.(get|query|find)\()",
    re.MULTILINE,
)


class NPlus1Detector:
    name = "optimization.nplus1_query"
    family = GapFamily.OPTIMIZATION
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            code = c.code
            loop_matches = list(_LOOP_RE.finditer(code))
            if not loop_matches:
                continue
            # Check if there's a DB/HTTP call after a loop start (within ~10 lines)
            for lm in loop_matches:
                loop_pos = lm.start()
                # Look at code after the loop keyword
                tail = code[loop_pos:loop_pos + 600]
                if _DB_CALL_RE.search(tail):
                    out.append(RawGap(
                        type=GapType.NPLUS1_QUERY,
                        primary_chunk_id=c.chunk_id,
                        title=f"`{c.name}` may have an N+1 query inside a loop",
                        detail=(
                            "A database or HTTP call appears inside a loop body — likely "
                            "executing one query per iteration instead of batching."
                        ),
                        suggestion=(
                            f"Batch the query before the loop in `{c.symbol_path}`, "
                            "or use a JOIN / bulk-fetch to retrieve all rows at once."
                        ),
                        confidence=0.55,  # heuristic: false positives possible
                        impact=ctx.impact(c),
                        churn_factor=ctx.churn_factor(c),
                        evidence=[ctx.evidence_for(c)],
                    ))
                    break  # one finding per function is enough
        return out


# ── SecurityPatternDetector ───────────────────────────────────────────────────

_SEC_PATTERNS: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "string_concat_sql",
        re.compile(r'(execute|query)\s*\(\s*["\'].*?\+|f["\'].*?SELECT.*?\{', re.IGNORECASE),
        "Possible SQL string concatenation (injection risk)",
        "Use parameterized queries / ORM instead of string formatting into SQL.",
    ),
    (
        "hardcoded_secret",
        re.compile(
            r'(password|secret|api_key|apikey|token|passwd)\s*=\s*["\'][^"\']{6,}["\']',
            re.IGNORECASE,
        ),
        "Possible hardcoded credential",
        "Move the value to an environment variable and load via os.getenv() or a secrets manager.",
    ),
    (
        "weak_hash",
        re.compile(r'\b(md5|sha1)\s*\(|hashlib\.(md5|sha1)\s*\(', re.IGNORECASE),
        "Weak hash algorithm (MD5 or SHA1)",
        "Use hashlib.sha256() or stronger for any security-sensitive hashing.",
    ),
    (
        "bare_except",
        re.compile(r'^\s*except\s*:', re.MULTILINE),
        "Bare `except:` swallows all exceptions including KeyboardInterrupt",
        "Catch specific exception types or use `except Exception:` at minimum.",
    ),
    (
        "no_timeout_http",
        re.compile(
            r'(requests|httpx)\.(get|post|put|delete|patch)\s*\([^)]*\)',
            re.IGNORECASE,
        ),
        "HTTP call without explicit timeout",
        "Add a timeout parameter: requests.get(url, timeout=30) to prevent indefinite hangs.",
    ),
]

# Filter: only flag no_timeout_http when `timeout=` is absent from the same call
_TIMEOUT_PRESENT_RE = re.compile(r'timeout\s*=')


def _no_timeout(code_snippet: str) -> bool:
    return not _TIMEOUT_PRESENT_RE.search(code_snippet)


class SecurityPatternDetector:
    name = "optimization.security_pattern"
    family = GapFamily.OPTIMIZATION
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            for pattern_name, rx, title_tmpl, suggestion in _SEC_PATTERNS:
                m = rx.search(c.code)
                if not m:
                    continue
                if pattern_name == "no_timeout_http":
                    # Only flag if the matching call segment has no timeout=
                    call_segment = c.code[max(0, m.start() - 10): m.end() + 100]
                    if not _no_timeout(call_segment):
                        continue
                out.append(RawGap(
                    type=GapType.SECURITY_PATTERN,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}`: {title_tmpl}",
                    detail=f"Pattern `{pattern_name}` matched in `{c.symbol_path}`.",
                    suggestion=suggestion,
                    confidence=0.70,
                    impact=ctx.impact(c),
                    churn_factor=ctx.churn_factor(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


# ── SyncInAsyncDetector ───────────────────────────────────────────────────────

_ASYNC_DEF_RE = re.compile(r'\basync\s+def\b')
_BLOCKING_RE = re.compile(
    r'\b(time\.sleep\s*\(|open\s*\(|subprocess\.(run|call|check_output)\s*\('
    r'|requests\.(get|post|put|delete|patch)\s*\('
    r'|socket\.(connect|recv|send)\s*\()',
    re.IGNORECASE,
)


class SyncInAsyncDetector:
    name = "optimization.sync_in_async"
    family = GapFamily.OPTIMIZATION
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            if not _ASYNC_DEF_RE.search(c.code):
                continue
            m = _BLOCKING_RE.search(c.code)
            if not m:
                continue
            call = m.group(0).rstrip("(")
            out.append(RawGap(
                type=GapType.SYNC_IN_ASYNC,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` uses blocking `{call}` inside an async function",
                detail=(
                    f"Blocking call `{call}` in an async function blocks the event loop, "
                    "degrading concurrency for all concurrent requests."
                ),
                suggestion=(
                    f"Replace with an async equivalent (e.g. `asyncio.sleep`, `aiofiles.open`, "
                    "`httpx.AsyncClient`) or offload with `asyncio.to_thread()`."
                ),
                confidence=0.75,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


# ── MissingPaginationDetector ─────────────────────────────────────────────────

# Flags route handlers that query all records but have no pagination parameters.
_LIST_ROUTE_RE = re.compile(
    r'@\w+\.(get|router\.get)\s*\(.*?\)',
    re.IGNORECASE | re.DOTALL,
)
_ALL_QUERY_RE = re.compile(
    r'\.(all\(\)|fetchall\(\)|find\(\)|list\()',
    re.IGNORECASE,
)
_PAGINATION_RE = re.compile(
    r'\b(limit|offset|page|per_page|cursor|skip|take)\b',
    re.IGNORECASE,
)


class MissingPaginationDetector:
    name = "optimization.missing_pagination"
    family = GapFamily.OPTIMIZATION
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            # Must look like a list/GET route handler
            if not (_LIST_ROUTE_RE.search(c.code) or
                    any(d in ("get", "router.get", "app.get") for d in c.decorators)):
                continue
            if not _ALL_QUERY_RE.search(c.code):
                continue
            if _PAGINATION_RE.search(c.code):
                continue
            out.append(RawGap(
                type=GapType.MISSING_PAGINATION,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` returns all records without pagination",
                detail=(
                    "Endpoint fetches all rows (`.all()` / `.fetchall()`) without limit/offset "
                    "parameters — will degrade or OOM as data grows."
                ),
                suggestion=(
                    f"Add `limit` and `offset` (or cursor-based) parameters to `{c.symbol_path}` "
                    "and push them into the query."
                ),
                confidence=0.60,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


def detectors() -> list:
    return [
        SecurityPatternDetector(),   # highest severity first
        NPlus1Detector(),
        SyncInAsyncDetector(),
        MissingPaginationDetector(),
        GodFunctionDetector(),
    ]
