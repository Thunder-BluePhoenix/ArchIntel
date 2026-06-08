"""GET /cost/summary + /cost/repo/{repo_id} — spend tracking (docs/20 §20.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.cost import CostSummary, RepoCostReport
from archintel.deps import get_engine

router = APIRouter()


@router.get("/cost/summary", response_model=CostSummary)
def cost_summary(engine: ArchIntelEngine = Depends(get_engine)) -> CostSummary:
    """Total spend with by-repo / by-provider / by-operation breakdowns."""
    return engine.cost_summary()


@router.get("/cost/repo/{repo_id}", response_model=RepoCostReport)
def cost_repo(repo_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> RepoCostReport:
    """Per-repo cost breakdown (index cost + per-operation + token totals)."""
    return engine.cost_repo(repo_id)
