"""GET /chunks/{repo_id}/{chunk_id} — citation drill-down (docs/05 §5.7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.chunkview import ChunkView
from archintel.deps import get_engine

router = APIRouter()


@router.get("/chunks/{repo_id}/{chunk_id}", response_model=ChunkView)
def get_chunk(
    repo_id: str, chunk_id: str, engine: ArchIntelEngine = Depends(get_engine)
) -> ChunkView:
    """Return a single chunk's code + location (raises 404 via handlers if absent)."""
    return engine.get_chunk(repo_id, chunk_id)
