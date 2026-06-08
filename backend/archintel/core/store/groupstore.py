"""SQLite repo-group store (docs/13 §13.2). Groups + members; framework-free.

A non-breaking overlay: member repos remain independent single-repo indexes. WAL +
CREATE-IF-NOT-EXISTS self-heal, consistent with the other derived stores.
"""

from __future__ import annotations

import sqlite3
import time
import uuid
from pathlib import Path

from archintel.core.models.group import RepoGroup

_SCHEMA = """
CREATE TABLE IF NOT EXISTS repo_groups (
    group_id        TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    created_at      INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS repo_group_members (
    group_id  TEXT NOT NULL,
    repo_id   TEXT NOT NULL,
    PRIMARY KEY (group_id, repo_id)
);
"""


class GroupStore:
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

    def create(self, name: str, embedding_model: str, member_repo_ids: list[str]) -> RepoGroup:
        gid = "grp_" + uuid.uuid4().hex[:12]
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO repo_groups (group_id, name, embedding_model, created_at) "
                "VALUES (?,?,?,?)",
                (gid, name, embedding_model, now),
            )
            conn.executemany(
                "INSERT OR IGNORE INTO repo_group_members (group_id, repo_id) VALUES (?,?)",
                [(gid, rid) for rid in member_repo_ids],
            )
        return RepoGroup(group_id=gid, name=name, embedding_model=embedding_model,
                         member_repo_ids=list(member_repo_ids), created_at=now)

    def get(self, group_id: str) -> RepoGroup | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM repo_groups WHERE group_id=?", (group_id,)
            ).fetchone()
            if row is None:
                return None
            members = [
                r["repo_id"] for r in conn.execute(
                    "SELECT repo_id FROM repo_group_members WHERE group_id=?", (group_id,)
                )
            ]
        return RepoGroup(group_id=row["group_id"], name=row["name"],
                         embedding_model=row["embedding_model"], member_repo_ids=members,
                         created_at=row["created_at"])

    def list_all(self) -> list[RepoGroup]:
        with self._connect() as conn:
            ids = [r["group_id"] for r in conn.execute("SELECT group_id FROM repo_groups")]
        return [g for g in (self.get(i) for i in ids) if g is not None]

    def add_member(self, group_id: str, repo_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO repo_group_members (group_id, repo_id) VALUES (?,?)",
                (group_id, repo_id),
            )

    def remove_member(self, group_id: str, repo_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM repo_group_members WHERE group_id=? AND repo_id=?",
                (group_id, repo_id),
            )
