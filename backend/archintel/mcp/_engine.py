"""Engine singleton for the MCP surface (mirrors deps.py without FastAPI)."""

from __future__ import annotations

from functools import lru_cache

from archintel.config import get_settings
from archintel.core.engine import ArchIntelEngine


@lru_cache
def get_engine() -> ArchIntelEngine:
    return ArchIntelEngine(get_settings())
