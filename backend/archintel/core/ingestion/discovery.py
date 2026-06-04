"""File discovery (docs/06 §6.1 step 2).

Walks the cloned tree, applies default excludes + a size cap, and classifies each kept
file by language. Phase 0 uses a built-in exclude set; full .gitignore handling via
`pathspec` is a Phase 1 refinement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from archintel.core.chunking.base import language_for_path
from archintel.core.models.chunk import Language

# Directories never indexed (docs/06 §6.1 step 2).
DEFAULT_EXCLUDE_DIRS = {
    ".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__",
    ".next", ".mypy_cache", ".pytest_cache", ".ruff_cache", "vendor",
    "site-packages", ".tox", ".gradle", "target", ".idea", ".vscode",
}


@dataclass
class DiscoveredFile:
    path: str            # repo-relative
    abs_path: Path
    language: Language
    size: int


@dataclass
class DiscoveryResult:
    files: list[DiscoveredFile] = field(default_factory=list)
    discovered: int = 0
    excluded_by_dir: int = 0
    excluded_by_size: int = 0
    excluded_by_language: int = 0


class Discovery:
    """Discover indexable files under a repo root."""

    def __init__(self, max_files: int, max_file_bytes: int) -> None:
        self._max_files = max_files
        self._max_file_bytes = max_file_bytes

    def discover(self, root: Path) -> DiscoveryResult:
        """Return the file manifest + counts (counts feed quality metrics, docs/21)."""
        result = DiscoveryResult()
        for abs_path in sorted(root.rglob("*")):
            if not abs_path.is_file():
                continue
            rel_parts = abs_path.relative_to(root).parts
            if any(part in DEFAULT_EXCLUDE_DIRS for part in rel_parts):
                result.excluded_by_dir += 1
                continue
            result.discovered += 1
            language = language_for_path(abs_path.name)
            if language is Language.OTHER:
                result.excluded_by_language += 1
                continue
            try:
                size = abs_path.stat().st_size
            except OSError:
                continue
            if size > self._max_file_bytes:
                result.excluded_by_size += 1
                continue
            rel = "/".join(rel_parts)
            result.files.append(
                DiscoveredFile(path=rel, abs_path=abs_path, language=language, size=size)
            )
            if len(result.files) >= self._max_files:
                break
        return result
