"""SQLite gap store (docs/02 §2.6, docs/04 §4.8).

Materialized Gap records per repo, with filter/sort/paging for GET /repo-gaps. Replaced
wholesale on (re)index, but `first_seen_at` is preserved across runs so gap age is tracked.
Shares the SQLite file with the registry + graph store; WAL mode.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from archintel.core.models.gap import Gap, GapEvidence, GapFamily, GapType, Severity

_SCHEMA = """
CREATE TABLE IF NOT EXISTS gaps (
    gap_id            TEXT PRIMARY KEY,
    repo_id           TEXT NOT NULL,
    type              TEXT NOT NULL,
    family            TEXT NOT NULL,
    severity          TEXT NOT NULL,
    score             REAL NOT NULL,
    title             TEXT NOT NULL,
    detail            TEXT NOT NULL,
    suggestion        TEXT,
    primary_chunk_id  TEXT NOT NULL,
    evidence_json     TEXT NOT NULL DEFAULT '[]',
    type_weight       REAL NOT NULL DEFAULT 0,
    impact            REAL NOT NULL DEFAULT 0,
    recency_factor    REAL NOT NULL DEFAULT 0,
    confidence        REAL NOT NULL DEFAULT 0,
    detector          TEXT NOT NULL DEFAULT '',
    detector_version  INTEGER NOT NULL DEFAULT 1,
    detected_at       INTEGER NOT NULL DEFAULT 0,
    first_seen_at     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_gaps_repo ON gaps(repo_id);
CREATE INDEX IF NOT EXISTS idx_gaps_repo_family ON gaps(repo_id, family);
CREATE INDEX IF NOT EXISTS idx_gaps_repo_severity ON gaps(repo_id, severity);

CREATE TABLE IF NOT EXISTS gap_runs (
    repo_id        TEXT PRIMARY KEY,
    computed_at    INTEGER NOT NULL,
    commit_sha     TEXT,
    gap_count      INTEGER NOT NULL DEFAULT 0
);
"""

_SELF_HEAL = [
    "ALTER TABLE gaps ADD COLUMN first_seen_at INTEGER",
]

_SEVERITY_RANK = {
    Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2,
    Severity.HIGH: 3, Severity.CRITICAL: 4,
}


@dataclass
class GapPage:
    gaps: list[Gap]
    total: int
    counts_by_family: dict[str, int]
    counts_by_severity: dict[str, int]
    computed_at: int | None
    commit_sha: str | None


class GapStore:
    """Persisted gap records keyed by repo."""

    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._path = db_path
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            for stmt in _SELF_HEAL:
                try:
                    conn.execute(stmt)
                except sqlite3.OperationalError:
                    pass  # column already exists

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def get_prior_first_seen(self, repo_id: str) -> dict[str, int]:
        """Return {gap_id: first_seen_at} for all existing gaps of this repo."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT gap_id, first_seen_at FROM gaps "
                "WHERE repo_id=? AND first_seen_at IS NOT NULL",
                (repo_id,),
            ).fetchall()
        return {r["gap_id"]: r["first_seen_at"] for r in rows}

    def replace_repo(
        self, repo_id: str, gaps: list[Gap], *, computed_at: int, commit_sha: str | None
    ) -> None:
        """Atomically replace a repo's gaps + record the run (freshness, docs/09 §9.5).

        Preserves `first_seen_at` for gap_ids that already existed so gap age accumulates.
        """
        with self._connect() as conn:
            conn.execute("DELETE FROM gaps WHERE repo_id=?", (repo_id,))
            conn.executemany(
                """INSERT INTO gaps (gap_id, repo_id, type, family, severity, score, title,
                       detail, suggestion, primary_chunk_id, evidence_json, type_weight,
                       impact, recency_factor, confidence, detector, detector_version,
                       detected_at, first_seen_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        g.gap_id, repo_id, g.type.value, g.family.value, g.severity.value,
                        g.score, g.title, g.detail, g.suggestion, g.primary_chunk_id,
                        json.dumps([e.model_dump() for e in g.evidence]),
                        g.type_weight, g.impact, g.recency_factor, g.confidence,
                        g.detector, g.detector_version, g.detected_at,
                        g.first_seen_at,
                    )
                    for g in gaps
                ],
            )
            conn.execute(
                """INSERT INTO gap_runs (repo_id, computed_at, commit_sha, gap_count)
                   VALUES (?,?,?,?)
                   ON CONFLICT(repo_id) DO UPDATE SET
                     computed_at=excluded.computed_at, commit_sha=excluded.commit_sha,
                     gap_count=excluded.gap_count""",
                (repo_id, computed_at, commit_sha, len(gaps)),
            )

    def run_info(self, repo_id: str) -> tuple[int | None, str | None]:
        """Return (computed_at, commit_sha) of the last gap run, or (None, None)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT computed_at, commit_sha FROM gap_runs WHERE repo_id=?", (repo_id,)
            ).fetchone()
        return (row["computed_at"], row["commit_sha"]) if row else (None, None)

    def query(
        self,
        repo_id: str,
        *,
        family: str | None = None,
        gap_type: str | None = None,
        min_severity: str | None = None,
        path_prefix: str | None = None,
        chunk_id: str | None = None,
        sort: str = "score",
        limit: int = 50,
        offset: int = 0,
    ) -> GapPage:
        """Filtered, sorted, paged gaps + family/severity counts for the whole repo."""
        with self._connect() as conn:
            all_rows = conn.execute("SELECT * FROM gaps WHERE repo_id=?", (repo_id,)).fetchall()

        rows = [self._row_to_gap(r) for r in all_rows]
        # filters
        if chunk_id:
            rows = [g for g in rows if g.primary_chunk_id == chunk_id]
        if family:
            rows = [g for g in rows if g.family.value == family]
        if gap_type:
            rows = [g for g in rows if g.type.value == gap_type]
        if min_severity:
            floor = _SEVERITY_RANK.get(Severity(min_severity), 0)
            rows = [g for g in rows if _SEVERITY_RANK[g.severity] >= floor]
        if path_prefix:
            rows = [
                g for g in rows
                if any(e.file.startswith(path_prefix) for e in g.evidence)
            ]
        # counts over the filtered set
        counts_family: dict[str, int] = {}
        counts_sev: dict[str, int] = {}
        for g in rows:
            counts_family[g.family.value] = counts_family.get(g.family.value, 0) + 1
            counts_sev[g.severity.value] = counts_sev.get(g.severity.value, 0) + 1
        # sort
        if sort == "severity":
            rows.sort(key=lambda g: (-_SEVERITY_RANK[g.severity], -g.score))
        elif sort == "recency":
            rows.sort(key=lambda g: -g.recency_factor)
        elif sort == "age":
            # oldest first — longest-lived gaps float to top
            rows.sort(key=lambda g: (g.first_seen_at or g.detected_at))
        else:
            rows.sort(key=lambda g: -g.score)
        total = len(rows)
        computed_at, commit_sha = self.run_info(repo_id)
        return GapPage(
            gaps=rows[offset : offset + limit],
            total=total,
            counts_by_family=counts_family,
            counts_by_severity=counts_sev,
            computed_at=computed_at,
            commit_sha=commit_sha,
        )

    def gaps_for_chunks(self, repo_id: str, chunk_ids: set[str]) -> list[Gap]:
        """All gaps whose primary chunk is in `chunk_ids` (for chat gap injection, docs/09 §9.2)."""
        if not chunk_ids:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM gaps WHERE repo_id=?", (repo_id,)
            ).fetchall()
        gaps = [self._row_to_gap(r) for r in rows if r["primary_chunk_id"] in chunk_ids]
        return sorted(gaps, key=lambda g: -g.score)

    def count(self, repo_id: str) -> int:
        with self._connect() as conn:
            return int(
                conn.execute("SELECT COUNT(*) FROM gaps WHERE repo_id=?", (repo_id,)).fetchone()[0]
            )

    @staticmethod
    def _row_to_gap(r: sqlite3.Row) -> Gap:
        keys = r.keys()
        return Gap(
            gap_id=r["gap_id"], repo_id=r["repo_id"], type=GapType(r["type"]),
            family=GapFamily(r["family"]), severity=Severity(r["severity"]), score=r["score"],
            title=r["title"], detail=r["detail"], suggestion=r["suggestion"],
            primary_chunk_id=r["primary_chunk_id"],
            evidence=[GapEvidence(**e) for e in json.loads(r["evidence_json"])],
            type_weight=r["type_weight"], impact=r["impact"], recency_factor=r["recency_factor"],
            confidence=r["confidence"], detector=r["detector"],
            detector_version=r["detector_version"], detected_at=r["detected_at"],
            first_seen_at=r["first_seen_at"] if "first_seen_at" in keys else None,
        )
