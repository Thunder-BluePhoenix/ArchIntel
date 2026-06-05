"""Unit test for the semantic embedder (skipped if sentence-transformers not installed)."""

from __future__ import annotations

import pytest

pytest.importorskip("sentence_transformers", reason="optional [semantic] extra not installed")

from archintel.core.providers.embeddings import (  # noqa: E402
    SentenceTransformerEmbeddingProvider,
)


def test_semantic_similarity_beats_lexical_mismatch():
    emb = SentenceTransformerEmbeddingProvider("all-MiniLM-L6-v2")
    q, related, unrelated = emb.embed(
        ["how is a user authenticated",
         "verify the access token and load the account",  # semantically close, few shared words
         "render the dashboard chart layout"]
    )
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert emb.dimension == 384
    assert dot(q, related) > dot(q, unrelated)  # meaning, not lexical overlap


def test_empty_batch():
    emb = SentenceTransformerEmbeddingProvider("all-MiniLM-L6-v2")
    assert emb.embed([]) == []
