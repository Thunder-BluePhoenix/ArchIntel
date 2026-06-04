"""In-process background job queue (Phase 0).

A thread-pool-backed queue with per-key (repo_id) serialization so two index jobs for
the same repo never run concurrently (docs/12 §12.6.1). The interface (`submit`) is kept
small so it can be re-backed by Celery/RQ later without touching callers (docs/27 §7).
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

import structlog

log = structlog.get_logger(__name__)


class InProcessJobQueue:
    """Submit callables to a bounded thread pool, serialized per key."""

    def __init__(self, max_workers: int = 2) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ai-job")
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._futures: dict[str, Future] = {}

    def _lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def submit(self, key: str, fn: Callable[[], object]) -> str:
        """Schedule `fn` to run in the pool, serialized by `key`. Returns a job_id.

        If a job for `key` is already running, this one waits on the per-key lock so
        they execute sequentially (latest-wins is the caller's concern in Phase 0).
        """
        job_id = f"job_{uuid.uuid4().hex[:8]}"
        lock = self._lock_for(key)

        def _runner() -> object:
            with lock:
                log.info("job.start", job_id=job_id, key=key)
                try:
                    result = fn()
                    log.info("job.done", job_id=job_id, key=key)
                    return result
                except Exception as exc:  # noqa: BLE001 - logged; surfaced via registry
                    log.error("job.error", job_id=job_id, key=key, error=str(exc))
                    raise

        future = self._pool.submit(_runner)
        self._futures[job_id] = future
        return job_id

    def shutdown(self) -> None:
        """Shut down the pool (called on app shutdown)."""
        self._pool.shutdown(wait=False, cancel_futures=True)
