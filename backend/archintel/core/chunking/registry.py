"""Chunker registry — maps a file path to the chunker that handles it (docs/24 §2 step 3)."""

from __future__ import annotations

from archintel.core.chunking.base import Chunker
from archintel.core.chunking.naive import NaiveChunker


def default_chunkers(window_lines: int = 50) -> list[Chunker]:
    """Return the ordered chunker list. Phase 0: just the naive chunker.

    Phase 1 prepends PythonChunker() and TreeSitterChunker() ahead of the naive fallback.
    """
    return [NaiveChunker(window_lines=window_lines)]


def pick_chunker(chunkers: list[Chunker], path: str) -> Chunker | None:
    """Return the first chunker that can handle `path`, or None."""
    for chunker in chunkers:
        if chunker.can_handle(path):
            return chunker
    return None
