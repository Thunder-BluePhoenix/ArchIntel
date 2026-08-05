"""Chunker protocol + helpers (docs/24 §2).

A Chunker MUST NOT raise on malformed input — it returns [] and lets the caller log
(skip-and-continue, docs/26 §2d). It emits canonical Chunks minus the graph-derived
fields (calls_out/called_by/has_test), which a later phase fills.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from archintel.core.ids import content_hash, make_chunk_id
from archintel.core.models.chunk import Chunk, ChunkType, Language

# Extension → Language mapping for Phase 0 discovery/chunking.
EXTENSION_LANGUAGE: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JSX,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TSX,
    ".md": Language.MARKDOWN,
    ".markdown": Language.MARKDOWN,
    ".rst": Language.MARKDOWN,  # docs; reST headings handled by DocChunker
}


def language_for_path(path: str) -> Language:
    """Classify a file path to a Language by extension (OTHER if unknown)."""
    lower = path.lower()
    for ext, lang in EXTENSION_LANGUAGE.items():
        if lower.endswith(ext):
            return lang
    return Language.OTHER


def is_test_path(path: str) -> bool:
    """Heuristic test-file detection (docs/06 §6.2)."""
    p = path.lower()
    return (
        "/tests/" in p
        or "/__tests__/" in p
        or p.startswith("tests/")
        or p.endswith((".test.ts", ".test.js", ".spec.ts", ".spec.js", "_test.py"))
        or p.rsplit("/", 1)[-1].startswith("test_")
    )


def build_chunk(
    *,
    repo_id: str,
    path: str,
    language: Language,
    code: str,
    name: str,
    symbol_path: str,
    start_line: int,
    end_line: int,
    chunk_type: ChunkType,
    embedding_model: str | None,
) -> Chunk:
    """Construct a Chunk, computing content_hash + chunk_id deterministically."""
    chash = content_hash(code)
    return Chunk(
        chunk_id=make_chunk_id(repo_id, path, symbol_path, chash),
        repo_id=repo_id,
        type=chunk_type,
        name=name,
        file=path,
        language=language,
        code=code,
        symbol_path=symbol_path,
        start_line=start_line,
        end_line=end_line,
        content_hash=chash,
        embedding_model=embedding_model,
    )


@runtime_checkable
class Chunker(Protocol):
    """Language-specific chunker."""

    def can_handle(self, path: str) -> bool:
        """True if this chunker should process `path`."""
        ...

    def chunk(self, repo_id: str, path: str, source: str, embedding_model: str) -> list[Chunk]:
        """Parse source into canonical Chunks. Must never raise on bad input."""
        ...
