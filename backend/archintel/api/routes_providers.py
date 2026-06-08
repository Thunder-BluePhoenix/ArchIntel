"""GET /providers — configured LLM providers + capabilities + active chain (docs/05, Phase 7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.provider import ProvidersInfo
from archintel.deps import get_engine

router = APIRouter()


@router.get("/providers", response_model=ProvidersInfo)
def providers(engine: ArchIntelEngine = Depends(get_engine)) -> ProvidersInfo:
    """List the active provider(s) and every configurable LLM provider's capabilities."""
    return engine.providers_info()
