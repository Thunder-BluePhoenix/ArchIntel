"""SQLite health-score store (docs/17 §17.3).

Time-series of health scores per repo — one row per index/re-index — so the web app can
draw a trend. Shares the SQLite file with the other stores; WAL mode. Schema self-heals via
CREATE IF NOT EXISTS (consistent with the graph/gap stores; Alembic is the authoritative
schema for the registry).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from archintel.core.models.health import HealthScore, HealthTrendPoint, SubScores

_SCHEMA = """
CREATE TABLE IF NOT EXISTS repo_health_scores (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id       TEXT NOT NULL,
    computed_at   INTEGER NOT NULL,
    commit_sha    TEXT,
    overall       REAL,
    test_coverage REAL,
    doc_coverage  REAL,
    staleness     REAL,
    dead_code     REAL,
    chunk_count   INTEGER NOT NULL DEFAULT 0,
    exported_count INTEGER NOT NULL DEFAULT 0,
    staleness_confidence TEXT NOT NULL DEFAULT 'high'
);
CREATE INDEX IF NOT EXISTS idx_health_repo ON repo_health_scores(repo_id, computed_at);
"""


class HealthStore:
    """Persisted health-score history keyed by repo."""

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

    def record(self, score: HealthScore) -> None:
        """Append a health-score data point (one per index)."""
        s = score.sub_scores
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO repo_health_scores (repo_id, computed_at, commit_sha, overall,
                       test_coverage, doc_coverage, staleness, dead_code, chunk_count,
                       exported_count, staleness_confidence)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    score.repo_id, score.computed_at, score.commit_sha, score.overall,
                    s.test_coverage, s.doc_coverage, s.staleness, s.dead_code,
                    score.chunk_count, score.exported_count, score.staleness_confidence,
                ),
            )

    def latest(self, repo_id: str) -> HealthScore | None:
        """Return the most recent health score, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM repo_health_scores WHERE repo_id=? "
                "ORDER BY computed_at DESC, id DESC LIMIT 1",
                (repo_id,),
            ).fetchone()
        if row is None:
            return None
        return HealthScore(
            repo_id=row["repo_id"], overall=row["overall"],
            sub_scores=SubScores(
                test_coverage=row["test_coverage"], doc_coverage=row["doc_coverage"],
                staleness=row["staleness"], dead_code=row["dead_code"],
            ),
            chunk_count=row["chunk_count"], exported_count=row["exported_count"],
            staleness_confidence=row["staleness_confidence"],
            commit_sha=row["commit_sha"], computed_at=row["computed_at"],
        )

    def trend(self, repo_id: str, limit: int = 30) -> list[HealthTrendPoint]:
        """Return the overall-score series (oldest→newest) for a sparkline."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT computed_at, commit_sha, overall FROM repo_health_scores "
                "WHERE repo_id=? ORDER BY computed_at DESC, id DESC LIMIT ?",
                (repo_id, limit),
            ).fetchall()
        points = [
            HealthTrendPoint(computed_at=r["computed_at"], commit_sha=r["commit_sha"],
                             overall=r["overall"])
            for r in rows
        ]
        return list(reversed(points))
