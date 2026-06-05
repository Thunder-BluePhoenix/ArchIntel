"""Unit tests for embedding-text composition (docs/06 §6.3)."""

from __future__ import annotations

from archintel.core.chunking.python_chunker import PythonChunker
from archintel.core.retrieval.embedding_text import build_embedding_text


def test_composition_includes_identity_signature_docstring():
    src = (
        "def verify_token(token: str) -> dict:\n"
        "    '''Verify an auth token.'''\n"
        "    return {}\n"
    )
    chunk = next(c for c in PythonChunker().chunk("r", "app/auth.py", src, "m")
                 if c.name == "verify_token")
    text = build_embedding_text(chunk)
    assert "app.auth.verify_token" in text   # symbol path (identity)
    assert "def verify_token(token: str) -> dict" in text  # signature
    assert "Verify an auth token." in text   # docstring
    assert "[function] [python]" in text     # type/language header
    assert "---" in text                      # separator before code body


def test_large_body_is_truncated():
    from archintel.core.models.chunk import Chunk, ChunkType, Language

    big = Chunk(
        chunk_id="c", repo_id="r", type=ChunkType.FUNCTION, name="f", file="a.py",
        language=Language.PYTHON, code="x" * 9000, symbol_path="a.f",
        start_line=1, end_line=300, content_hash="h",
    )
    text = build_embedding_text(big)
    assert "[truncated]" in text
    assert len(text) < 9000
