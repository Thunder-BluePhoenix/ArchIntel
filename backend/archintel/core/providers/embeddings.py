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


class SentenceTransformerEmbeddingProvider:
    """Real semantic embedder via sentence-transformers (Phase 1 production option).

    Optional dependency (`pip install -e "backend[semantic]"`). Produces dense semantic
    vectors so retrieval matches on *meaning*, not just lexical overlap — the upgrade over
    the hash embedder. The model name is recorded as `name` and pins the collection
    (docs/02 §2.6), so switching embedders creates a fresh collection.
    """

    def __init__(self, model: str = "all-MiniLM-L6-v2") -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - depends on env
            raise RuntimeError(
                "sentence-transformers not installed; run "
                '`uv pip install -e "backend[semantic]"`'
            ) from exc
        self._model = SentenceTransformer(model)
        self.name = model.split("/")[-1]
        self.dimension = int(self._model.get_sentence_embedding_dimension())
        self.max_batch = 64

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        """Embed a batch into L2-normalized dense semantic vectors."""
        batch = list(texts)
        if not batch:
            return []
        vectors = self._model.encode(
            batch, normalize_embeddings=True, show_progress_bar=False
        )
        return [list(map(float, v)) for v in vectors]
