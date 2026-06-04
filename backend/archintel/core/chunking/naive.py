"""Naive line-window chunker (Phase 0 placeholder for AST chunking, docs/06 §6.2).

Splits each file into fixed-size line windows, each becoming one MODULE/DOC chunk. This
is intentionally simple — it exercises the end-to-end loop (chunk → embed → store →
retrieve) without parsing. Phase 1 replaces it with AST chunkers behind the same protocol.
"""

from __future__ import annotations

from archintel.core.chunking.base import (
    build_chunk,
    is_test_path,
    language_for_path,
)
from archintel.core.models.chunk import Chunk, ChunkType, Language


class NaiveChunker:
    """Chunk any text file into fixed line windows."""

    def __init__(self, window_lines: int = 50) -> None:
        self.window_lines = max(1, window_lines)

    def can_handle(self, path: str) -> bool:
        """Phase 0 handles any non-OTHER language (text source files)."""
        return language_for_path(path) is not Language.OTHER

    def chunk(self, repo_id: str, path: str, source: str, embedding_model: str) -> list[Chunk]:
        """Split source into line windows; never raises on bad input."""
        if not source.strip():
            return []
        language = language_for_path(path)
        if language is Language.MARKDOWN:
            chunk_type = ChunkType.DOC
        elif is_test_path(path):
            chunk_type = ChunkType.TEST
        else:
            chunk_type = ChunkType.MODULE

        lines = source.splitlines()
        chunks: list[Chunk] = []
        total = len(lines)
        part = 0
        for start in range(0, total, self.window_lines):
            end = min(start + self.window_lines, total)
            window = "\n".join(lines[start:end])
            if not window.strip():
                continue
            part += 1
            multipart = total > self.window_lines
            name = f"{path}#{part}" if multipart else path
            symbol_path = f"{path}#{part}" if multipart else path
            chunks.append(
                build_chunk(
                    repo_id=repo_id,
                    path=path,
                    language=language,
                    code=window,
                    name=name,
                    symbol_path=symbol_path,
                    start_line=start + 1,  # 1-based, inclusive
                    end_line=end,
                    chunk_type=chunk_type,
                    embedding_model=embedding_model,
                )
            )
        return chunks
