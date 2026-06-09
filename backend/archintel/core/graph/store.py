"""SQLite-backed graph store (docs/02 §2.6, docs/06 §6.4).

Authoritative call graph: nodes + edges with bidirectional indexes for O(1) neighbor
lookup in either direction. Shares the SQLite file with the repo registry. A repo's graph
is replaced wholesale on (re)index. WAL mode for concurrent readers (docs/26 §4b).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from archintel.core.graph.builder import Edge, NodeMetrics
from archintel.core.models.chunk import Chunk

_SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    chunk_id     TEXT PRIMARY KEY,
    repo_id      TEXT NOT NULL,
    name         TEXT NOT NULL,
    symbol_path  TEXT NOT NULL,
    file         TEXT NOT NULL,
    type         TEXT NOT NULL,
    language     TEXT NOT NULL,
    is_exported  INTEGER NOT NULL DEFAULT 0,
    is_entrypoint INTEGER NOT NULL DEFAULT 0,
    has_test     INTEGER NOT NULL DEFAULT 0,
    start_line   INTEGER NOT NULL DEFAULT 0,
    end_line     INTEGER NOT NULL DEFAULT 0,
    in_degree    INTEGER NOT NULL DEFAULT 0,
    out_degree   INTEGER NOT NULL DEFAULT 0,
    centrality   REAL NOT NULL DEFAULT 0.0,
    external_calls TEXT NOT NULL DEFAULT '[]',
    provided_routes TEXT NOT NULL DEFAULT '[]',
    consumed_routes TEXT NOT NULL DEFAULT '[]',
    last_modified_commit TEXT,
    last_modified_ts     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_nodes_repo ON nodes(repo_id);

CREATE TABLE IF NOT EXISTS edges (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id     TEXT NOT NULL,
    source_id   TEXT NOT NULL,
    target_id   TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'call',
    confidence  REAL NOT NULL DEFAULT 1.0,
    external    INTEGER NOT NULL DEFAULT 0,
    weight      INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(repo_id, source_id);
CREATE INDEX IF NOT EXISTS idx_edges_tgt ON edges(repo_id, target_id);
"""


@dataclass
class Neighbor:
    chunk_id: str
    confidence: float
    kind: str


class GraphStore:
    """Persisted call graph (nodes + edges) keyed by repo."""

    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._path = db_path
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            # idempotent self-heal for DBs created before external_calls was added
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(nodes)")}
            for col in ("external_calls", "provided_routes", "consumed_routes"):
                if col not in cols:
                    conn.execute(
                        f"ALTER TABLE nodes ADD COLUMN {col} TEXT NOT NULL DEFAULT '[]'"
                    )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def replace_repo(
        self,
        repo_id: str,
        nodes: list[Chunk],
        edges: list[Edge],
        metrics: dict[str, NodeMetrics],
    ) -> None:
        """Atomically replace a repo's graph (delete old rows, insert fresh)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM nodes WHERE repo_id=?", (repo_id,))
            conn.execute("DELETE FROM edges WHERE repo_id=?", (repo_id,))
            conn.executemany(
                """INSERT INTO nodes (chunk_id, repo_id, name, symbol_path, file, type,
                       language, is_exported, is_entrypoint, has_test, start_line, end_line,
                       in_degree, out_degree, centrality, external_calls,
                       provided_routes, consumed_routes,
                       last_modified_commit, last_modified_ts)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        n.chunk_id, repo_id, n.name, n.symbol_path, n.file, n.type.value,
                        n.language.value, int(n.is_exported), int(n.is_entrypoint),
                        int(n.has_test), n.start_line, n.end_line,
                        metrics[n.chunk_id].in_degree,
                        metrics[n.chunk_id].out_degree,
                        metrics[n.chunk_id].centrality,
                        json.dumps(n.external_calls),
                        json.dumps(n.provided_routes),
                        json.dumps(n.consumed_routes),
                        n.last_modified_commit, n.last_modified_ts,
                    )
                    for n in nodes
                ],
            )
            conn.executemany(
                """INSERT INTO edges (repo_id, source_id, target_id, kind, confidence,
                       external, weight) VALUES (?,?,?,?,?,?,?)""",
                [
                    (repo_id, e.source_id, e.target_id, e.kind, e.confidence,
                     int(e.external), e.weight)
                    for e in edges
                ],
            )

    def neighbors(self, repo_id: str, chunk_id: str, direction: str = "out") -> list[Neighbor]:
        """Return immediate neighbors. direction: 'out' (callees) | 'in' (callers) | 'both'."""
        with self._connect() as conn:
            rows: list[sqlite3.Row] = []
            if direction in ("out", "both"):
                rows += conn.execute(
                    "SELECT target_id AS nid, confidence, kind FROM edges "
                    "WHERE repo_id=? AND source_id=?",
                    (repo_id, chunk_id),
                ).fetchall()
            if direction in ("in", "both"):
                rows += conn.execute(
                    "SELECT source_id AS nid, confidence, kind FROM edges "
                    "WHERE repo_id=? AND target_id=?",
                    (repo_id, chunk_id),
                ).fetchall()
        return [Neighbor(r["nid"], r["confidence"], r["kind"]) for r in rows]

    def counts(self, repo_id: str) -> tuple[int, int]:
        """Return (node_count, edge_count) for a repo."""
        with self._connect() as conn:
            n = conn.execute("SELECT COUNT(*) FROM nodes WHERE repo_id=?", (repo_id,)).fetchone()[0]
            e = conn.execute("SELECT COUNT(*) FROM edges WHERE repo_id=?", (repo_id,)).fetchone()[0]
        return int(n), int(e)

    def get_node(self, repo_id: str, chunk_id: str) -> dict | None:
        """Fetch a single node row as a dict, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM nodes WHERE repo_id=? AND chunk_id=?", (repo_id, chunk_id)
            ).fetchone()
        return dict(row) if row else None

    def all_nodes(self, repo_id: str) -> list[dict]:
        """All node rows for a repo (for graph export)."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM nodes WHERE repo_id=?", (repo_id,)).fetchall()
        return [dict(r) for r in rows]

    def all_edges(self, repo_id: str) -> list[dict]:
        """All edge rows for a repo (for graph export)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT source_id, target_id, kind, confidence, external, weight "
                "FROM edges WHERE repo_id=?",
                (repo_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def find_by_symbol(self, repo_id: str, symbol_path: str) -> str | None:
        """Resolve a symbol_path (or its short suffix) to a chunk_id, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT chunk_id FROM nodes WHERE repo_id=? AND symbol_path=?",
                (repo_id, symbol_path),
            ).fetchone()
            if row:
                return row["chunk_id"]
            # fall back to a suffix match (e.g. "Flask.dispatch_request")
            row = conn.execute(
                "SELECT chunk_id FROM nodes WHERE repo_id=? AND symbol_path LIKE ? "
                "ORDER BY centrality DESC LIMIT 1",
                (repo_id, f"%{symbol_path}"),
            ).fetchone()
        return row["chunk_id"] if row else None
