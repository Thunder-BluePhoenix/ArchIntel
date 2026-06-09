"""SQLite episodic-memory store (docs/22 §22.4).

Stores past Q&A per repo/session with the question's embedding, so a later recall can
surface relevant prior findings by cosine similarity. Framework-free; WAL; self-heal.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path

from archintel.core.models.synapse import Episode

_SCHEMA = """
CREATE TABLE IF NOT EXISTS episode_memory (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id     TEXT NOT NULL,
    session_id  TEXT,
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    citation_ids TEXT NOT NULL DEFAULT '[]',
    embedding   TEXT NOT NULL DEFAULT '[]',
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episode_repo ON episode_memory(repo_id);
"""


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class EpisodeStore:
    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._path = db_path
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def add(
        self, repo_id: str, session_id: str | None, question: str, answer: str,
        citation_ids: list[str], embedding: list[float],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO episode_memory
                   (repo_id, session_id, question, answer, citation_ids, embedding, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (repo_id, session_id, question, answer, json.dumps(citation_ids),
                 json.dumps(embedding), int(time.time())),
            )

    def relevant(
        self, repo_id: str, query_embedding: list[float], top_k: int = 3, min_relevance: float = 0.3
    ) -> list[Episode]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM episode_memory WHERE repo_id=?", (repo_id,)
            ).fetchall()
        scored: list[Episode] = []
        for r in rows:
            rel = _cosine(query_embedding, json.loads(r["embedding"] or "[]"))
            if rel >= min_relevance:
                scored.append(Episode(
                    question=r["question"], answer=r["answer"],
                    citation_ids=json.loads(r["citation_ids"] or "[]"),
                    created_at=r["created_at"], relevance=round(rel, 4),
                ))
        scored.sort(key=lambda e: -e.relevance)
        return scored[:top_k]

    def forget(self, repo_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM episode_memory WHERE repo_id=?", (repo_id,))
