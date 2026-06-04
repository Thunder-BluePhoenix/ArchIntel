"""Index job — the long-running task submitted to the queue (docs/03).

Thin wrapper that runs the engine's synchronous index() inside a background worker.
Errors are already recorded to the registry by the pipeline (docs/26 §2); here we just
let them propagate so the queue logs them.
"""

from __future__ import annotations

from collections.abc import Callable

from archintel.core.engine import ArchIntelEngine


def make_index_job(
    engine: ArchIntelEngine, repo_url: str, ref: str | None, force_reindex: bool
) -> Callable[[], object]:
    """Return a zero-arg callable that indexes the repo when run by the queue."""

    def _job() -> object:
        return engine.index(repo_url, ref=ref, force_reindex=force_reindex)

    return _job
