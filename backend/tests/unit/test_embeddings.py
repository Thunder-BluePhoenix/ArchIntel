"""Unit tests for the local hash embedder (docs/06 §6.3, Phase 0 placeholder)."""

from __future__ import annotations

import math

from archintel.core.providers.embeddings import LocalHashEmbeddingProvider


def test_dimension_and_determinism():
    emb = LocalHashEmbeddingProvider(dimension=128)
    v1 = emb.embed(["def verify_token(token): pass"])[0]
    v2 = emb.embed(["def verify_token(token): pass"])[0]
    assert len(v1) == 128
    assert v1 == v2  # deterministic


def test_vectors_are_l2_normalized():
    emb = LocalHashEmbeddingProvider(dimension=64)
    v = emb.embed(["some code with several tokens here"])[0]
    norm = math.sqrt(sum(x * x for x in v))
    assert abs(norm - 1.0) < 1e-6


def test_empty_text_is_zero_vector():
    emb = LocalHashEmbeddingProvider(dimension=32)
    v = emb.embed([""])[0]
    assert v == [0.0] * 32


def test_lexical_overlap_increases_similarity():
    emb = LocalHashEmbeddingProvider(dimension=256)
    base, similar, different = emb.embed(
        ["authenticate user verify token",
         "verify token authenticate user session",
         "render html template page layout"]
    )
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert dot(base, similar) > dot(base, different)
