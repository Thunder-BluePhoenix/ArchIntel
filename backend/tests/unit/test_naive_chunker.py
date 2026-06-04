"""Unit tests for the Phase 0 naive chunker (docs/06 §6.2)."""

from __future__ import annotations

from archintel.core.chunking.naive import NaiveChunker
from archintel.core.models.chunk import ChunkType, Language


def test_empty_file_returns_no_chunks():
    assert NaiveChunker().chunk("repo", "app/empty.py", "   \n\n", "m") == []


def test_small_file_one_chunk_whole_path_name():
    chunks = NaiveChunker(window_lines=50).chunk("repo", "app/a.py", "x = 1\ny = 2\n", "m")
    assert len(chunks) == 1
    c = chunks[0]
    assert c.file == "app/a.py"
    assert c.symbol_path == "app/a.py"  # not multipart
    assert c.start_line == 1
    assert c.end_line == 2
    assert c.language is Language.PYTHON
    assert c.type is ChunkType.MODULE


def test_large_file_splits_into_windows():
    source = "\n".join(f"line{i}" for i in range(1, 121))  # 120 lines
    chunks = NaiveChunker(window_lines=50).chunk("repo", "a.py", source, "m")
    assert len(chunks) == 3  # 50 + 50 + 20
    assert chunks[0].start_line == 1 and chunks[0].end_line == 50
    assert chunks[1].start_line == 51 and chunks[1].end_line == 100
    assert chunks[2].start_line == 101 and chunks[2].end_line == 120
    assert chunks[0].symbol_path == "a.py#1"  # multipart naming


def test_markdown_is_doc_type():
    chunks = NaiveChunker().chunk("repo", "README.md", "# Title\n\ntext\n", "m")
    assert chunks[0].type is ChunkType.DOC
    assert chunks[0].language is Language.MARKDOWN


def test_test_path_is_test_type():
    chunks = NaiveChunker().chunk("repo", "tests/test_x.py", "def test_y():\n    assert 1\n", "m")
    assert chunks[0].type is ChunkType.TEST


def test_chunker_can_handle_known_languages_only():
    ch = NaiveChunker()
    assert ch.can_handle("a.py")
    assert ch.can_handle("b.ts")
    assert not ch.can_handle("c.bin")
    assert not ch.can_handle("data.csv")
