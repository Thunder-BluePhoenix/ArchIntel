"""GET /healthz — liveness + provider/store reachability (docs/05 §5.7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel import __version__
from archintel.core.engine import ArchIntelEngine
from archintel.deps import get_engine

router = APIRouter()


@router.get("/healthz")
def healthz(engine: ArchIntelEngine = Depends(get_engine)) -> dict:
    """Return overall status plus per-dependency reachability."""
    health = engine.health()
    ok = health.get("chroma") == "reachable" and health.get("registry") == "reachable"
    return {
        "status": "ok" if ok else "degraded",
        "version": __version__,
        "chroma": health["chroma"],
        "registry": health["registry"],
        "providers": {"llm": health["llm_provider"], "embedder": health["embedder"]},
    }
