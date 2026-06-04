"""POST /index-repo — start (or reuse) indexing (docs/05 §5.2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.repo import IndexRequest, IndexResponse, RepoState
from archintel.deps import get_engine, get_job_queue
from archintel.jobs.index_job import make_index_job
from archintel.jobs.queue import InProcessJobQueue

router = APIRouter()


@router.post("/index-repo")
def index_repo(
    req: IndexRequest,
    engine: ArchIntelEngine = Depends(get_engine),
    queue: InProcessJobQueue = Depends(get_job_queue),
) -> JSONResponse:
    """Kick off async indexing; returns 202 + a poll URL.

    If the repo is already READY for the same (url, embedder) and not force_reindex,
    returns 200 immediately (idempotent reuse, exit criterion).
    """
    repo_id = engine.repo_id_for(req.repo_url, req.ref)
    existing = engine.registry.get(repo_id)
    if existing and existing.state is RepoState.READY and not req.force_reindex:
        body = IndexResponse(
            repo_id=repo_id,
            state=RepoState.READY,
            job_id="reused",
            poll_url=f"/api/v1/repo-status/{repo_id}",
        )
        return JSONResponse(status_code=200, content=body.model_dump())

    job = make_index_job(engine, req.repo_url, req.ref, req.force_reindex)
    job_id = queue.submit(repo_id, job)
    body = IndexResponse(
        repo_id=repo_id,
        state=RepoState.QUEUED,
        job_id=job_id,
        poll_url=f"/api/v1/repo-status/{repo_id}",
    )
    return JSONResponse(status_code=202, content=body.model_dump())
