"""POST /graph-query — natural-language graph queries (docs/19)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.graph import GraphQueryRequest, GraphQueryResult
from archintel.deps import get_engine

router = APIRouter()


@router.post("/graph-query", response_model=GraphQueryResult)
def graph_query(
    req: GraphQueryRequest, engine: ArchIntelEngine = Depends(get_engine)
) -> GraphQueryResult:
    """Translate a question into a graph slice (+ the interpretation; confirm if low-confidence)."""
    return engine.graph_query(req.repo_id, req.question, req.confirm)
