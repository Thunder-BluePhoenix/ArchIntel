"""Embedding providers.

Phase 0 default: `LocalHashEmbeddingProvider` — a dependency-free, deterministic
bag-of-tokens hashing embedder. It gives lexical (not semantic) similarity, which is
enough to exercise the end-to-end retrieval loop without a second API key or a heavy
model. Real embeddings (hosted code embedder / sentence-transformer) replace it in
Phase 1/7; the per-collection `embedding_model` pin (docs/02 §2.6) keeps them from mixing.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")


class LocalHashEmbeddingProvider:
    """Deterministic hashed bag-of-tokens embedder (Phase 0 placeholder)."""

    def __init__(self, model: str = "hash-bow-512", dimension: int = 512) -> None:
        self.name = model
        self.dimension = dimension
        self.max_batch = 512

    def _embed_one(self, text: str) -> list[float]:
        """Hash tokens into a fixed-dimension, L2-normalized term-frequency vector."""
        vec = [0.0] * self.dimension
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return vec
        for tok in tokens:
            h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dimension
            sign = 1.0 if (h >> 8) & 1 else -1.0  # signed hashing reduces collisions
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        """Embed a batch of texts."""
        return [self._embed_one(t) for t in texts]
