"""FastAPI dependencies — process-wide singletons (docs/03)."""

from __future__ import annotations

from functools import lru_cache

from archintel.config import Settings, get_settings
from archintel.core.engine import ArchIntelEngine
from archintel.jobs.queue import InProcessJobQueue


@lru_cache
def get_engine() -> ArchIntelEngine:
    """Return the singleton engine (one per process)."""
    settings: Settings = get_settings()
    return ArchIntelEngine(settings)


@lru_cache
def get_job_queue() -> InProcessJobQueue:
    """Return the singleton background job queue."""
    return InProcessJobQueue(max_workers=2)
