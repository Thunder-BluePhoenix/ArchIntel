"""SQLite repo registry (docs/02 §2.6, docs/04 §4.8).

Alembic (`backend/alembic/`, `make migrate`) is the authoritative schema. This
`CREATE TABLE IF NOT EXISTS` init remains as an idempotent dev self-heal and is kept
identical to migration 0001, so the app works with or without a migration step.
WAL mode is enabled for concurrent readers with a writer (docs/26 §4b).
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from archintel.core.models.repo import RepoRecord, RepoState, RepoStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS repos (
    repo_id         TEXT PRIMARY KEY,
    repo_url        TEXT NOT NULL,
    owner           TEXT NOT NULL,
    name            TEXT NOT NULL,
    ref             TEXT NOT NULL,
    commit_sha      TEXT,
    state           TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    chunk_count     INTEGER NOT NULL DEFAULT 0,
    languages       TEXT NOT NULL DEFAULT '{}',
    progress        REAL NOT NULL DEFAULT 0.0,
    step_detail     TEXT,
    indexed_at      INTEGER,
    error           TEXT
);
"""


class RepoRegistry:
    """Repo metadata + indexing state, persisted in SQLite."""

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

    def ping(self) -> bool:
        """Return True if the registry DB is reachable (used by /healthz)."""
        try:
            with self._connect() as conn:
                conn.execute("SELECT 1 FROM repos LIMIT 1")
            return True
        except sqlite3.Error:
            return False

    def upsert(self, record: RepoRecord) -> None:
        """Insert or replace a repo record."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO repos (repo_id, repo_url, owner, name, ref, commit_sha,
                                   state, embedding_model, chunk_count, languages,
                                   indexed_at, error)
                VALUES (:repo_id, :repo_url, :owner, :name, :ref, :commit_sha,
                        :state, :embedding_model, :chunk_count, :languages,
                        :indexed_at, :error)
                ON CONFLICT(repo_id) DO UPDATE SET
                    repo_url=excluded.repo_url, owner=excluded.owner, name=excluded.name,
                    ref=excluded.ref, commit_sha=excluded.commit_sha, state=excluded.state,
                    embedding_model=excluded.embedding_model, chunk_count=excluded.chunk_count,
                    languages=excluded.languages, indexed_at=excluded.indexed_at,
                    error=excluded.error
                """,
                {
                    "repo_id": record.repo_id,
                    "repo_url": record.repo_url,
                    "owner": record.owner,
                    "name": record.name,
                    "ref": record.ref,
                    "commit_sha": record.commit_sha,
                    "state": record.state.value,
                    "embedding_model": record.embedding_model,
                    "chunk_count": record.chunk_count,
                    "languages": json.dumps(record.languages),
                    "indexed_at": record.indexed_at,
                    "error": record.error,
                },
            )

    def set_progress(
        self,
        repo_id: str,
        state: RepoState,
        progress: float,
        step_detail: str | None = None,
    ) -> None:
        """Update the live state/progress fields during an index job."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE repos SET state=?, progress=?, step_detail=? WHERE repo_id=?",
                (state.value, progress, step_detail, repo_id),
            )

    def mark_failed(self, repo_id: str, error: str) -> None:
        """Mark a repo's index job as failed with an error message."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE repos SET state=?, error=? WHERE repo_id=?",
                (RepoState.FAILED.value, error, repo_id),
            )

    def mark_ready(self, repo_id: str, chunk_count: int, languages: dict[str, int]) -> None:
        """Mark a repo READY with final counts."""
        with self._connect() as conn:
            conn.execute(
                """UPDATE repos SET state=?, progress=1.0, step_detail=NULL,
                   chunk_count=?, languages=?, indexed_at=?, error=NULL WHERE repo_id=?""",
                (
                    RepoState.READY.value,
                    chunk_count,
                    json.dumps(languages),
                    int(time.time()),
                    repo_id,
                ),
            )

    def delete(self, repo_id: str) -> None:
        """Remove a repo's registry row (used by forget/purge, docs/22 §22.2)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM repos WHERE repo_id=?", (repo_id,))

    def get(self, repo_id: str) -> RepoRecord | None:
        """Fetch a repo record, or None if unknown."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM repos WHERE repo_id=?", (repo_id,)).fetchone()
        if row is None:
            return None
        return RepoRecord(
            repo_id=row["repo_id"],
            repo_url=row["repo_url"],
            owner=row["owner"],
            name=row["name"],
            ref=row["ref"],
            commit_sha=row["commit_sha"],
            state=RepoState(row["state"]),
            embedding_model=row["embedding_model"],
            chunk_count=row["chunk_count"],
            languages=json.loads(row["languages"]),
            indexed_at=row["indexed_at"],
            error=row["error"],
        )

    def get_status(self, repo_id: str) -> RepoStatus | None:
        """Fetch the live status view for /repo-status."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT repo_id, state, progress, step_detail, chunk_count, error "
                "FROM repos WHERE repo_id=?",
                (repo_id,),
            ).fetchone()
        if row is None:
            return None
        return RepoStatus(
            repo_id=row["repo_id"],
            state=RepoState(row["state"]),
            progress=row["progress"],
            step_detail=row["step_detail"],
            chunk_count=row["chunk_count"],
            error=row["error"],
        )

    def list_all(self) -> list[RepoRecord]:
        """List every registered repo."""
        with self._connect() as conn:
            rows = conn.execute("SELECT repo_id FROM repos ORDER BY indexed_at DESC").fetchall()
        return [r for r in (self.get(row["repo_id"]) for row in rows) if r is not None]
