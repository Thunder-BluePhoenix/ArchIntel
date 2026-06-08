"""POST /diff-chat — diff-aware chat with blast radius + gap delta (docs/16)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.diff import DiffChatRequest, DiffChatResponse
from archintel.deps import get_engine

router = APIRouter()


@router.post("/diff-chat", response_model=DiffChatResponse)
def diff_chat(
    req: DiffChatRequest, engine: ArchIntelEngine = Depends(get_engine)
) -> DiffChatResponse:
    """Review a change: overlay the diff, report blast radius + gap delta, answer the question."""
    return engine.diff_chat(req)
