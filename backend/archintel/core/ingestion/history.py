"""Commit history ingestion — stores recent commit messages in SQLite for context retrieval.

Indexed at pipeline time as lightweight text (no embeddings needed — file-path lookup).
Used to answer "why does this code exist?" and "when was X changed?" questions by injecting
relevant commit context into chat answers and gap suggestions.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from dataclasses import dataclass
from pathlib import Path

import structlog

log = structlog.get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS commit_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id     TEXT NOT NULL,
    sha         TEXT NOT NULL,
    author      TEXT,
    ts          INTEGER,
    message     TEXT NOT NULL,
    files_json  TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_ch_repo    ON commit_history(repo_id);
CREATE INDEX IF NOT EXISTS idx_ch_repo_sha ON commit_history(repo_id, sha);
"""

_MAX_COMMITS = 500
_MAX_MSG_CHARS = 500


@dataclass
class CommitRecord:
    sha: str
    author: str | None
    ts: int | None
    message: str
    files: list[str]


class CommitHistoryStore:
    """SQLite-backed store for recent commit messages per repo."""

    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._path = db_path
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def replace_repo(self, repo_id: str, commits: list[CommitRecord]) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM commit_history WHERE repo_id=?", (repo_id,))
            conn.executemany(
                "INSERT INTO commit_history (repo_id, sha, author, ts, message, files_json) "
                "VALUES (?,?,?,?,?,?)",
                [
                    (repo_id, c.sha, c.author, c.ts, c.message[:_MAX_MSG_CHARS],
                     json.dumps(c.files[:50]))
                    for c in commits
                ],
            )

    def for_file(self, repo_id: str, rel_path: str, limit: int = 10) -> list[CommitRecord]:
        """Return commits that touched `rel_path`, newest first."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT sha, author, ts, message, files_json FROM commit_history "
                "WHERE repo_id=? AND files_json LIKE ? ORDER BY ts DESC LIMIT ?",
                (repo_id, f"%{rel_path}%", limit),
            ).fetchall()
        return [
            CommitRecord(
                sha=r["sha"], author=r["author"], ts=r["ts"],
                message=r["message"], files=json.loads(r["files_json"]),
            )
            for r in rows
        ]

    def recent(self, repo_id: str, limit: int = 20) -> list[CommitRecord]:
        """Return the most recent commits for a repo, newest first."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT sha, author, ts, message, files_json FROM commit_history "
                "WHERE repo_id=? ORDER BY ts DESC LIMIT ?",
                (repo_id, limit),
            ).fetchall()
        return [
            CommitRecord(
                sha=r["sha"], author=r["author"], ts=r["ts"],
                message=r["message"], files=json.loads(r["files_json"]),
            )
            for r in rows
        ]

    def search(self, repo_id: str, keyword: str, limit: int = 8) -> list[CommitRecord]:
        """Keyword search over commit messages (LIKE, no FTS needed for this scale)."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT sha, author, ts, message, files_json FROM commit_history "
                "WHERE repo_id=? AND message LIKE ? ORDER BY ts DESC LIMIT ?",
                (repo_id, f"%{keyword}%", limit),
            ).fetchall()
        return [
            CommitRecord(
                sha=r["sha"], author=r["author"], ts=r["ts"],
                message=r["message"], files=json.loads(r["files_json"]),
            )
            for r in rows
        ]


def ingest_history(repo_root: Path, limit: int = _MAX_COMMITS) -> list[CommitRecord]:
    """Read recent git log from `repo_root` and return CommitRecords."""
    if not (repo_root / ".git").exists():
        return []
    try:
        out = subprocess.run(
            ["git", "log", f"--max-count={limit}", "--name-only",
             "--format=COMMIT|%h|%ae|%ct|%s"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("history.ingest_failed", error=str(exc))
        return []

    records: list[CommitRecord] = []
    current: CommitRecord | None = None
    for line in out.stdout.splitlines():
        if line.startswith("COMMIT|"):
            if current is not None:
                records.append(current)
            parts = line.split("|", 4)
            sha = parts[1] if len(parts) > 1 else ""
            author = parts[2] if len(parts) > 2 else None
            ts_raw = parts[3] if len(parts) > 3 else ""
            msg = parts[4] if len(parts) > 4 else ""
            current = CommitRecord(
                sha=sha, author=author or None,
                ts=int(ts_raw) if ts_raw.isdigit() else None,
                message=msg, files=[],
            )
        elif line.strip() and current is not None:
            current.files.append(line.strip())

    if current is not None:
        records.append(current)

    log.info("history.ingested", count=len(records))
    return records
