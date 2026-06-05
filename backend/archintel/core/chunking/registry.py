"""Chunker registry — maps a file path to the chunker that handles it (docs/24 §2 step 3).

Phase 1 order: Python AST → tree-sitter (JS/TS family) → markdown docs → naive fallback.
The naive chunker remains last so any text file still produces *some* chunk if no
AST chunker claims it (e.g. an unsupported language or a tree-sitter load failure).
"""

from __future__ import annotations

from archintel.core.chunking.base import Chunker
from archintel.core.chunking.doc_chunker import DocChunker
from archintel.core.chunking.naive import NaiveChunker
from archintel.core.chunking.python_chunker import PythonChunker
from archintel.core.chunking.treesitter_chunker import TreeSitterChunker


def default_chunkers(window_lines: int = 50) -> list[Chunker]:
    """Return the ordered chunker list (first that `can_handle` wins)."""
    chunkers: list[Chunker] = [PythonChunker(), DocChunker()]
    ts = TreeSitterChunker()
    if ts.available:  # only register if grammars loaded (graceful degradation, docs/26)
        chunkers.append(ts)
    chunkers.append(NaiveChunker(window_lines=window_lines))
    return chunkers


def pick_chunker(chunkers: list[Chunker], path: str) -> Chunker | None:
    """Return the first chunker that can handle `path`, or None."""
    for chunker in chunkers:
        if chunker.can_handle(path):
            return chunker
    return None
