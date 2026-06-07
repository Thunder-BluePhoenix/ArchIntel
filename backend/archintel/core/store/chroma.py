"""ChromaDB access — one collection per repo (docs/02 §2.6, docs/04 §4.8).

We embed with our own EmbeddingProvider and pass vectors to Chroma directly, so Chroma's
own embedding function is unused. List-valued chunk metadata is JSON-encoded because
Chroma metadata must be flat scalars.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from archintel.core.ids import collection_name
from archintel.core.models.chunk import Chunk


class ChromaStore:
    """Thin wrapper over a persistent ChromaDB client."""

    def __init__(self, persist_dir: str) -> None:
        Path(persist_dir).mkdir(parents=True, exist_ok=True)
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self._client = chromadb.PersistentClient(
            path=persist_dir,
            settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
        )

    def ping(self) -> bool:
        """Return True if the client is reachable (used by /healthz)."""
        try:
            self._client.heartbeat()
            return True
        except Exception:  # noqa: BLE001
            return False

    def _collection(self, repo_id: str):  # noqa: ANN202
        return self._client.get_or_create_collection(
            name=collection_name(repo_id), metadata={"hnsw:space": "cosine"}
        )

    @staticmethod
    def _metadata(chunk: Chunk) -> dict[str, Any]:
        """Flatten a Chunk into Chroma-safe scalar metadata (docs/04 §4.8)."""
        return {
            "repo_id": chunk.repo_id,
            "path": chunk.file,
            "language": chunk.language.value,
            "type": chunk.type.value,
            "name": chunk.name,
            "symbol_path": chunk.symbol_path,
            "docstring": chunk.docstring or "",
            "decorators": json.dumps(chunk.decorators),
            "imports": json.dumps(chunk.imports),
            "calls_out": json.dumps(chunk.calls_out),
            "called_by": json.dumps(chunk.called_by),
            "has_test": chunk.has_test,
            "is_exported": chunk.is_exported,
            "is_entrypoint": chunk.is_entrypoint,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "last_modified_commit": chunk.last_modified_commit or "",
            "content_hash": chunk.content_hash,
            "embedding_model": chunk.embedding_model or "",
            "chunk_version": chunk.chunk_version,
        }

    def upsert_chunks(
        self, repo_id: str, chunks: list[Chunk], embeddings: list[list[float]]
    ) -> None:
        """Idempotently upsert chunks + their vectors into the repo's collection."""
        if not chunks:
            return
        col = self._collection(repo_id)
        col.upsert(
            ids=[c.chunk_id for c in chunks],
            embeddings=embeddings,
            documents=[c.code for c in chunks],
            metadatas=[self._metadata(c) for c in chunks],
        )

    def query(
        self, repo_id: str, query_embedding: list[float], top_k: int
    ) -> list[dict[str, Any]]:
        """Return up to top_k nearest chunks as dicts of {id, document, metadata, score}."""
        col = self._collection(repo_id)
        n = min(top_k, max(col.count(), 1))
        res = col.query(
            query_embeddings=[query_embedding],
            n_results=n,
            include=["documents", "metadatas", "distances"],
        )
        out: list[dict[str, Any]] = []
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        for i, cid in enumerate(ids):
            distance = dists[i] if i < len(dists) else 1.0
            out.append(
                {
                    "id": cid,
                    "document": docs[i] if i < len(docs) else "",
                    "metadata": metas[i] if i < len(metas) else {},
                    "score": 1.0 - float(distance),  # cosine distance → similarity
                }
            )
        return out

    def count(self, repo_id: str) -> int:
        """Number of chunks stored for a repo."""
        return self._collection(repo_id).count()

    def existing_ids(self, repo_id: str) -> set[str]:
        """Return the set of chunk_ids already stored for a repo (for re-index diffing)."""
        col = self._collection(repo_id)
        if col.count() == 0:
            return set()
        got = col.get(include=[])  # ids are always returned
        return set(got.get("ids", []) or [])

    def get_chunk(self, repo_id: str, chunk_id: str) -> dict[str, Any] | None:
        """Fetch one chunk's document + metadata by id, or None if absent."""
        col = self._collection(repo_id)
        got = col.get(ids=[chunk_id], include=["documents", "metadatas"])
        ids = got.get("ids", []) or []
        if not ids:
            return None
        docs = got.get("documents", []) or []
        metas = got.get("metadatas", []) or []
        return {
            "id": ids[0],
            "document": docs[0] if docs else "",
            "metadata": metas[0] if metas else {},
        }

    def delete_chunks(self, repo_id: str, ids: list[str]) -> None:
        """Delete specific chunk_ids from a repo's collection (removed on re-index)."""
        if not ids:
            return
        self._collection(repo_id).delete(ids=ids)

    def delete_repo(self, repo_id: str) -> None:
        """Drop a repo's entire collection."""
        try:
            self._client.delete_collection(collection_name(repo_id))
        except Exception:  # noqa: BLE001 - already absent
            pass
