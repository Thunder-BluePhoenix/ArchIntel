"""GET /repo-status/{repo_id} — indexing progress (docs/05 §5.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.repo import RepoStatus
from archintel.deps import get_engine

router = APIRouter()


@router.get("/repo-status/{repo_id}", response_model=RepoStatus)
def repo_status(repo_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> RepoStatus:
    """Return the live status for a repo (raises 404 via handler if unknown)."""
    return engine.status(repo_id)
