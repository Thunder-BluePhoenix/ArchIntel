"""Unit tests for the markdown doc chunker (docs/06 §6.2)."""

from __future__ import annotations

from archintel.core.chunking.doc_chunker import DocChunker
from archintel.core.models.chunk import ChunkType, Language

CH = DocChunker()


def test_empty_returns_no_chunks():
    assert CH.chunk("r", "README.md", "\n\n", "m") == []


def test_splits_on_headings():
    src = "# Title\n\nintro\n\n## Setup\n\nrun it\n\n## Usage\n\nuse it\n"
    chunks = CH.chunk("r", "README.md", src, "m")
    names = [c.name for c in chunks]
    assert "Setup" in names and "Usage" in names
    setup = next(c for c in chunks if c.name == "Setup")
    assert setup.type is ChunkType.DOC
    assert setup.language is Language.MARKDOWN
    assert setup.symbol_path == "README.md#setup"
    assert "run it" in setup.code


def test_no_headings_single_chunk():
    chunks = CH.chunk("r", "notes.md", "just some text\nmore text\n", "m")
    assert len(chunks) == 1
    assert chunks[0].type is ChunkType.DOC


def test_can_handle():
    assert CH.can_handle("README.md")
    assert CH.can_handle("docs/guide.markdown")
    assert not CH.can_handle("app.py")
