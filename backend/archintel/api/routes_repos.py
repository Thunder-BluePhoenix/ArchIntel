"""GET /repos — list every registered repo (docs/05 §5.7; used by the CLI + multi-repo)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.repo import RepoRecord
from archintel.deps import get_engine

router = APIRouter()


@router.get("/repos", response_model=list[RepoRecord])
def list_repos(engine: ArchIntelEngine = Depends(get_engine)) -> list[RepoRecord]:
    """Return all registered repos (most-recently-indexed first)."""
    return engine.list_indexed()
