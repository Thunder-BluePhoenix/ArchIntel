"""Infrastructure gap detectors — service-level concerns (layer 4 of intelligence stack).

These detect structural mismatches between what exists and what production-ready services
require: auth, observability, health checks, and environment documentation.

Detectors:
  AuthMissingDetector         — route handlers without authentication
  MissingHealthCheckDetector  — modules with routes but no /health endpoint
  MissingLoggingDetector      — high-centrality functions with no log calls
  EnvVarUndocumentedDetector  — os.getenv() calls for vars with no doc chunk reference
"""

from __future__ import annotations

import re

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_CALLABLE = {ChunkType.FUNCTION, ChunkType.METHOD}

# ── AuthMissingDetector ───────────────────────────────────────────────────────

_ROUTE_RE = re.compile(
    r'@\w+\.(get|post|put|delete|patch)\s*\(|@router\.(get|post|put|delete|patch)\s*\(',
    re.IGNORECASE,
)
_AUTH_DECO_RE = re.compile(
    r'@\w*(auth|login_required|jwt_required|permission|require_\w+|protected)\w*\s*[\(\n]',
    re.IGNORECASE,
)
_FASTAPI_AUTH_RE = re.compile(
    r'Depends\s*\(\s*\w*(auth|user|current_user|get_current|token|verify)\w*\s*\)',
    re.IGNORECASE,
)
_PUBLIC_INDICATORS_RE = re.compile(
    r'["\']/?(?:health|ping|status|docs|openapi|favicon|static|login|register|signup)["\']',
    re.IGNORECASE,
)


class AuthMissingDetector:
    name = "infrastructure.auth_missing"
    family = GapFamily.INFRASTRUCTURE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            if not _ROUTE_RE.search(c.code):
                continue
            # skip explicitly public endpoints
            if _PUBLIC_INDICATORS_RE.search(c.code):
                continue
            has_auth = bool(
                _AUTH_DECO_RE.search(c.code) or _FASTAPI_AUTH_RE.search(c.code)
            )
            if has_auth:
                continue
            out.append(RawGap(
                type=GapType.AUTH_MISSING,
                primary_chunk_id=c.chunk_id,
                title=f"`{c.name}` route has no authentication",
                detail=(
                    "Route handler has no auth decorator and no Depends(get_current_user) "
                    "pattern — unauthenticated callers can access this endpoint."
                ),
                suggestion=(
                    f"Add authentication to `{c.symbol_path}`: use a Depends() guard "
                    "or an auth decorator. Ensure all non-public routes require a valid token."
                ),
                confidence=0.65,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


# ── MissingHealthCheckDetector ────────────────────────────────────────────────

_HEALTH_PATH_RE = re.compile(r'["\']/?health[z]?["\']', re.IGNORECASE)
_ROUTER_FILE_RE = re.compile(r'(router|routes|api|app)', re.IGNORECASE)


class MissingHealthCheckDetector:
    name = "infrastructure.missing_health_check"
    family = GapFamily.INFRASTRUCTURE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """Find files with multiple routes but no /health endpoint."""
        out: list[RawGap] = []
        # Group chunks by file
        by_file: dict[str, list] = {}
        for c in ctx.chunks:
            by_file.setdefault(c.file, []).append(c)

        for file_path, chunks in by_file.items():
            # Only check files that look like route/API files
            if not _ROUTER_FILE_RE.search(file_path):
                continue
            route_chunks = [c for c in chunks if _ROUTE_RE.search(c.code)]
            if len(route_chunks) < 3:
                continue  # too small to bother
            # Check if any chunk in this file has a health endpoint
            all_code = "\n".join(c.code for c in chunks)
            if _HEALTH_PATH_RE.search(all_code):
                continue
            # Flag the first route chunk as anchor
            anchor = route_chunks[0]
            out.append(RawGap(
                type=GapType.MISSING_HEALTH_CHECK,
                primary_chunk_id=anchor.chunk_id,
                title=f"`{file_path}` has routes but no health check endpoint",
                detail=(
                    f"Found {len(route_chunks)} route handlers in {file_path} "
                    "but no /health or /healthz endpoint. "
                    "Load balancers and orchestrators need a health check to route traffic safely."
                ),
                suggestion=(
                    f"Add a GET /health endpoint to {file_path} that returns "
                    '`{"status": "ok"}` with a 200 status code.'
                ),
                confidence=0.70,
                impact=ctx.impact(anchor),
                churn_factor=ctx.churn_factor(anchor),
                evidence=[ctx.evidence_for(anchor)],
            ))
        return out


# ── MissingLoggingDetector ────────────────────────────────────────────────────

_LOG_RE = re.compile(
    r'\b(log\.|logger\.|logging\.|structlog\.|getLogger|print\s*\()',
    re.IGNORECASE,
)
_HIGH_CENTRALITY_THRESHOLD = 0.6  # only flag high-impact functions


class MissingLoggingDetector:
    name = "infrastructure.missing_logging"
    family = GapFamily.INFRASTRUCTURE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in _CALLABLE:
                continue
            impact = ctx.impact(c)
            if impact < _HIGH_CENTRALITY_THRESHOLD:
                continue  # only flag high-centrality functions
            if _LOG_RE.search(c.code):
                continue
            fan_in = len(c.called_by)
            out.append(RawGap(
                type=GapType.MISSING_LOGGING,
                primary_chunk_id=c.chunk_id,
                title=f"High-impact `{c.name}` has no logging",
                detail=(
                    f"`{c.symbol_path}` has {fan_in} callers (centrality {impact:.2f}) "
                    "but no log statements — failures here will be silent."
                ),
                suggestion=(
                    f"Add structured log calls to `{c.symbol_path}` at entry/exit "
                    "and on error paths so failures are observable in production."
                ),
                confidence=0.60,
                impact=impact,
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


# ── EnvVarUndocumentedDetector ────────────────────────────────────────────────

_ENV_GET_RE = re.compile(
    r'os\.(?:getenv|environ\.get)\s*\(\s*["\']([A-Z_][A-Z0-9_]+)["\']',
)
_ENV_DOC_RE = re.compile(r'[A-Z_][A-Z0-9_]{2,}')


# The code writes it itself (`os.environ["X"] = ...`) → internal handoff, not user config.
_ENV_SET_RE = re.compile(r'os\.environ\s*\[\s*["\']([A-Z_][A-Z0-9_]+)["\']\s*\]\s*=(?!=)'
                         r'|os\.environ\.setdefault\(\s*["\']([A-Z_][A-Z0-9_]+)')
_PLATFORM_ENV = frozenset({"PATH", "HOME", "USER", "SHELL", "TERM", "LANG", "TMPDIR", "TEMP",
                           "TMP", "CI", "PWD", "EDITOR", "DEBUG", "NO_COLOR", "TZ"})


class EnvVarUndocumentedDetector:
    name = "infrastructure.env_var_undocumented"
    family = GapFamily.INFRASTRUCTURE
    version = 2

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """Flag os.getenv() calls for vars that don't appear in any .env / config doc chunk."""
        # Collect all var names from doc/config chunks (env files, README, config.py)
        documented: set[str] = set()
        set_in_code: set[str] = set()
        for c in ctx.chunks:
            if c.type == ChunkType.DOC or "config" in c.file.lower() or ".env" in c.file:
                documented.update(_ENV_DOC_RE.findall(c.code))
            set_in_code.update(m.group(1) or m.group(2) for m in _ENV_SET_RE.finditer(c.code))

        out: list[RawGap] = []
        seen_vars: set[str] = set()
        for c in ctx.chunks:
            for m in _ENV_GET_RE.finditer(c.code):
                var_name = m.group(1)
                if (var_name in seen_vars or var_name in documented
                        or var_name in set_in_code or var_name in _PLATFORM_ENV
                        or var_name.startswith(("PYTHON", "PIP_", "VIRTUAL_ENV"))):
                    continue
                seen_vars.add(var_name)
                out.append(RawGap(
                    type=GapType.ENV_VAR_UNDOCUMENTED,
                    primary_chunk_id=c.chunk_id,
                    title=f"Env var `{var_name}` is used but not documented",
                    detail=(
                        f"`{var_name}` is read via os.getenv() in `{c.symbol_path}` "
                        "but does not appear in any config doc or .env.example file."
                    ),
                    suggestion=(
                        f"Add `{var_name}=` to your .env.example with a comment explaining "
                        "what it controls and whether it's required."
                    ),
                    confidence=0.70,
                    impact=ctx.impact(c),
                    churn_factor=ctx.churn_factor(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


_ORM_MODEL_RE = re.compile(
    r'(?:__tablename__\s*=\s*["\']([^"\']+)["\']|'
    r'class\s+\w+\s*\(\s*(?:db\.Model|Base|DeclarativeBase|Model)\s*\))',
    re.IGNORECASE,
)
_TABLE_NAME_RE = re.compile(r'__tablename__\s*=\s*["\']([^"\']+)["\']')
_MIGRATION_FILE_RE = re.compile(r'migration|alembic|migrate|schema_version', re.IGNORECASE)


class MissingMigrationDetector:
    """ORM model classes with no matching reference in any migration file."""

    name = "infrastructure.missing_migration"
    family = GapFamily.INFRASTRUCTURE
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        migration_code = " ".join(
            c.code for c in ctx.chunks if _MIGRATION_FILE_RE.search(c.file)
        )
        if not migration_code:
            return []  # no migrations at all → not actionable

        out: list[RawGap] = []
        seen_tables: set[str] = set()
        for c in ctx.chunks:
            if c.type is not ChunkType.CLASS or not _ORM_MODEL_RE.search(c.code):
                continue
            table_match = _TABLE_NAME_RE.search(c.code)
            table_name = table_match.group(1) if table_match else c.name.lower()
            if table_name in seen_tables:
                continue
            seen_tables.add(table_name)
            if table_name in migration_code or c.name in migration_code:
                continue
            out.append(RawGap(
                type=GapType.MISSING_MIGRATION,
                primary_chunk_id=c.chunk_id,
                title=f"ORM model `{c.name}` has no corresponding migration",
                detail=(
                    f"`{c.name}` defines an ORM model (table: `{table_name}`) "
                    "but no migration file references this table. "
                    "The database schema may be out of sync with the model."
                ),
                suggestion=(
                    f"Generate a migration for `{table_name}` — e.g. "
                    f"`alembic revision --autogenerate -m 'add {table_name}'` — "
                    "and review it before applying to production."
                ),
                confidence=0.60,
                impact=ctx.impact(c),
                churn_factor=ctx.churn_factor(c),
                evidence=[ctx.evidence_for(c)],
            ))
        return out


def detectors() -> list:
    return [
        AuthMissingDetector(),
        MissingHealthCheckDetector(),
        MissingLoggingDetector(),
        EnvVarUndocumentedDetector(),
        MissingMigrationDetector(),
    ]
