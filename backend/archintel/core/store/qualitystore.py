"""SQLite store for chunking-quality metrics (docs/21 §21.3).

One row per repo (latest index). Stored as JSON; surfaced in RepoStatus. Self-heal table,
consistent with the other derived stores.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from archintel.core.models.quality import ChunkQualityMetrics

_SCHEMA = """
CREATE TABLE IF NOT EXISTS quality_metrics (
    repo_id     TEXT PRIMARY KEY,
    metrics     TEXT NOT NULL,
    computed_at INTEGER NOT NULL
);
"""


class QualityStore:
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

    def put(self, repo_id: str, metrics: ChunkQualityMetrics) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO quality_metrics (repo_id, metrics, computed_at) "
                "VALUES (?,?,?)",
                (repo_id, metrics.model_dump_json(), metrics.computed_at),
            )

    def get(self, repo_id: str) -> ChunkQualityMetrics | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT metrics FROM quality_metrics WHERE repo_id=?", (repo_id,)
            ).fetchone()
        if row is None:
            return None
        return ChunkQualityMetrics.model_validate_json(row["metrics"])

    def delete(self, repo_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM quality_metrics WHERE repo_id=?", (repo_id,))
