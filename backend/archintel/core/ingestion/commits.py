"""Per-file commit metadata (docs/06 §6.1 step 3).

Resolves the last commit (short SHA + unix timestamp) that touched each file, so chunks
can carry `last_modified_commit` / `last_modified_ts` for the Phase 3 staleness detectors.
Commit metadata is *optional enrichment*: if git is unavailable or the clone is too
shallow, this degrades to None for the affected files and never blocks indexing (docs/26 §2j).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import structlog

log = structlog.get_logger(__name__)


class CommitInfo:
    """Lazily resolves last-modified commit info per file within a repo root."""

    def __init__(self, root: Path, enabled: bool = True) -> None:
        self._root = root
        self._enabled = enabled and (root / ".git").exists()
        self._cache: dict[str, tuple[str | None, int | None]] = {}
        self._author_cache: dict[str, str | None] = {}
        self._churn_cache: dict[str, int] = {}

    def for_file(self, rel_path: str) -> tuple[str | None, int | None]:
        """Return (short_sha, unix_ts) of the last commit touching `rel_path`, or (None, None)."""
        if not self._enabled:
            return (None, None)
        if rel_path in self._cache:
            return self._cache[rel_path]
        result = self._git_last_commit(rel_path)
        self._cache[rel_path] = result
        return result

    def for_file_full(self, rel_path: str) -> tuple[str | None, int | None, str | None]:
        """Return (short_sha, unix_ts, author_email) of the last commit, or (None, None, None)."""
        if not self._enabled:
            return (None, None, None)
        cache_key = f"full:{rel_path}"
        if cache_key in self._cache:
            sha, ts = self._cache[cache_key]
            return (sha, ts, self._author_cache.get(rel_path))
        try:
            out = subprocess.run(
                ["git", "log", "-1", "--format=%h %ct %ae", "--", rel_path],
                cwd=str(self._root),
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            line = out.stdout.strip()
            if not line:
                return (None, None, None)
            parts = line.split(" ", 2)
            sha = parts[0] or None
            ts = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
            author = parts[2].strip() if len(parts) > 2 else None
            self._cache[rel_path] = (sha, ts)
            self._author_cache[rel_path] = author
            return (sha, ts, author)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            log.warning("commits.full_lookup_failed", file=rel_path, error=str(exc))
            return (None, None, None)

    def churn_count(self, rel_path: str) -> int | None:
        """Count commits that have ever touched `rel_path` (cached)."""
        if not self._enabled:
            return None
        if rel_path in self._churn_cache:
            return self._churn_cache[rel_path]
        try:
            out = subprocess.run(
                ["git", "log", "--follow", "--format=%H", "--", rel_path],
                cwd=str(self._root),
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            count = len([ln for ln in out.stdout.strip().splitlines() if ln])
            self._churn_cache[rel_path] = count
            return count
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            log.warning("commits.churn_failed", file=rel_path, error=str(exc))
            return None

    def _git_last_commit(self, rel_path: str) -> tuple[str | None, int | None]:
        try:
            out = subprocess.run(
                ["git", "log", "-1", "--format=%h %ct", "--", rel_path],
                cwd=str(self._root),
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            line = out.stdout.strip()
            if not line:
                return (None, None)
            sha, _, ts = line.partition(" ")
            return (sha or None, int(ts) if ts.isdigit() else None)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            log.warning("commits.lookup_failed", file=rel_path, error=str(exc))
            return (None, None)
