"""GET /repos/{repo_id}/history — browse or search a repo's commit log (Layer 3 Historical)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from archintel.core.engine import ArchIntelEngine
from archintel.deps import get_engine

router = APIRouter()


class CommitOut(BaseModel):
    sha: str
    author: str | None
    ts: int | None
    message: str
    files: list[str]


class HistoryResponse(BaseModel):
    repo_id: str
    total: int
    commits: list[CommitOut]


@router.get("/repos/{repo_id}/history", response_model=HistoryResponse)
def get_history(
    repo_id: str,
    keyword: str | None = Query(default=None, description="Filter commits by keyword in message"),
    file: str | None = Query(default=None, description="Filter commits that touched this file"),
    limit: int = Query(default=20, ge=1, le=100),
    engine: ArchIntelEngine = Depends(get_engine),
) -> HistoryResponse:
    """Return recent commit history for a repo, optionally filtered by keyword or file path."""
    store = engine._history_store
    if keyword:
        records = store.search(repo_id, keyword, limit=limit)
    elif file:
        records = store.for_file(repo_id, file, limit=limit)
    else:
        records = store.recent(repo_id, limit=limit)
    commits = [
        CommitOut(sha=r.sha, author=r.author, ts=r.ts, message=r.message, files=r.files)
        for r in records
    ]
    return HistoryResponse(repo_id=repo_id, total=len(commits), commits=commits)
