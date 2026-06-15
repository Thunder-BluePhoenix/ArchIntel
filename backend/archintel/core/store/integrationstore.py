"""External integration token store — persists API keys for GitHub, Linear, etc.

Tokens are stored AES-CTR encrypted (same key as webhook secrets). Supports arbitrary
named integrations so new services can be added without schema changes.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS integrations (
    name       TEXT PRIMARY KEY,
    token_enc  BLOB NOT NULL,
    updated_at INTEGER NOT NULL
);
"""


class IntegrationStore:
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

    def set(self, name: str, token_enc: bytes) -> None:
        import time
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO integrations (name, token_enc, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET token_enc=excluded.token_enc, "
                "updated_at=excluded.updated_at",
                (name, token_enc, int(time.time())),
            )

    def get_enc(self, name: str) -> bytes | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT token_enc FROM integrations WHERE name=?", (name,)
            ).fetchone()
        return bytes(row["token_enc"]) if row else None

    def delete(self, name: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM integrations WHERE name=?", (name,))

    def configured(self) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute("SELECT name FROM integrations").fetchall()
        return [r["name"] for r in rows]
