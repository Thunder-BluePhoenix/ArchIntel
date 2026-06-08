"""GET /repo-graph/{repo_id} — call/dependency graph export for visualization (docs/05 §5.6)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.graph import GraphSlice
from archintel.deps import get_engine

router = APIRouter()


@router.get("/repo-graph/{repo_id}", response_model=GraphSlice)
def repo_graph(
    repo_id: str,
    level: str = Query("module", description="module | symbol"),
    focus: str | None = Query(None, description="symbol_path to center a subgraph on"),
    depth: int = Query(2, ge=1, le=5),
    direction: str = Query("both", description="in | out | both"),
    max_nodes: int = Query(500, ge=1, le=2000),
    include_external: bool = Query(False, description="include stdlib/3rd-party call targets"),
    engine: ArchIntelEngine = Depends(get_engine),
) -> GraphSlice:
    """Return a module-level or symbol-level (optionally focused) graph slice."""
    return engine.graph_slice(
        repo_id, level=level, focus=focus, depth=depth,
        direction=direction, max_nodes=max_nodes, include_external=include_external,
    )
