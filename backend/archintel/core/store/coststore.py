"""SQLite cost-event store (docs/20 §20.3).

Appends one row per metered LLM/embedding call and answers the aggregation queries behind
`/cost/*`, the per-repo index cost, and the per-user monthly cap. Shares the SQLite file;
WAL mode; CREATE-IF-NOT-EXISTS self-heal (derived store).
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cost_events (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id           TEXT,
    user_id           TEXT NOT NULL DEFAULT 'local',
    provider          TEXT NOT NULL,
    model             TEXT NOT NULL,
    operation         TEXT NOT NULL,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    embed_tokens      INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    local             INTEGER NOT NULL DEFAULT 0,
    created_at        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cost_repo ON cost_events(repo_id);
CREATE INDEX IF NOT EXISTS idx_cost_user ON cost_events(user_id, created_at);
"""


@dataclass
class CostEvent:
    provider: str
    model: str
    operation: str
    estimated_cost_usd: float
    local: bool = False
    repo_id: str | None = None
    user_id: str = "local"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    embed_tokens: int = 0


class CostStore:
    """Persisted cost events + aggregations."""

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

    def record(self, ev: CostEvent) -> None:
        """Append one cost event."""
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO cost_events (repo_id, user_id, provider, model, operation,
                       prompt_tokens, completion_tokens, embed_tokens, estimated_cost_usd,
                       local, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    ev.repo_id, ev.user_id, ev.provider, ev.model, ev.operation,
                    ev.prompt_tokens, ev.completion_tokens, ev.embed_tokens,
                    ev.estimated_cost_usd, int(ev.local), int(time.time()),
                ),
            )

    def _grouped(self, where: str, params: tuple, col: str) -> list[tuple[str, float, bool]]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {col} AS k, SUM(estimated_cost_usd) AS usd, MIN(local) AS loc "
                f"FROM cost_events WHERE {where} AND {col} IS NOT NULL "
                f"GROUP BY {col} ORDER BY usd DESC",
                params,
            ).fetchall()
        return [(r["k"], round(r["usd"] or 0.0, 6), bool(r["loc"])) for r in rows]

    def total(self, where: str = "1=1", params: tuple = ()) -> float:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT SUM(estimated_cost_usd) AS usd FROM cost_events WHERE {where}", params
            ).fetchone()
        return round(row["usd"] or 0.0, 6)

    def summary(self) -> dict:
        return {
            "total_usd": self.total(),
            "by_repo": self._grouped("1=1", (), "repo_id"),
            "by_provider": self._grouped("1=1", (), "provider"),
            "by_operation": self._grouped("1=1", (), "operation"),
        }

    def repo_report(self, repo_id: str) -> dict:
        with self._connect() as conn:
            tot = conn.execute(
                """SELECT SUM(estimated_cost_usd) usd, SUM(embed_tokens) et,
                          SUM(prompt_tokens) pt, SUM(completion_tokens) ct
                   FROM cost_events WHERE repo_id=?""",
                (repo_id,),
            ).fetchone()
            idx = conn.execute(
                "SELECT SUM(estimated_cost_usd) usd FROM cost_events "
                "WHERE repo_id=? AND operation='index'",
                (repo_id,),
            ).fetchone()
        return {
            "total_usd": round(tot["usd"] or 0.0, 6),
            "index_cost_usd": round(idx["usd"] or 0.0, 6),
            "by_operation": self._grouped("repo_id=?", (repo_id,), "operation"),
            "embed_tokens": int(tot["et"] or 0),
            "llm_prompt_tokens": int(tot["pt"] or 0),
            "llm_completion_tokens": int(tot["ct"] or 0),
        }

    def repo_index_cost(self, repo_id: str) -> float:
        return self.total("repo_id=? AND operation='index'", (repo_id,))

    def user_month_total(self, user_id: str) -> float:
        """Spend by a user in the trailing 30 days (for the monthly cap)."""
        since = int(time.time()) - 30 * 24 * 3600
        return self.total("user_id=? AND created_at>=?", (user_id, since))
