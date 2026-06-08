"""POST /webhooks/github — signed push → diff re-index (docs/18).

Validates the HMAC-SHA256 signature before doing any work, gates on registered repo +
tracked branch, and coalesces rapid pushes (a single in-flight re-index per repo re-clones
to the latest HEAD, so we keep the newest SHA without queueing duplicates).
"""

from __future__ import annotations

import json

import structlog
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from archintel.core.engine import ArchIntelEngine
from archintel.core.webhook.handler import decide_push, verify_signature
from archintel.deps import get_engine, get_job_queue
from archintel.jobs.index_job import make_index_job
from archintel.jobs.queue import InProcessJobQueue

router = APIRouter()
log = structlog.get_logger("archintel.webhook")

_inflight: set[str] = set()  # repo_ids with a re-index pending/running (coalescing)


def _norm(url: str) -> str:
    return url.rstrip("/").removesuffix(".git").lower()


def _json(status: int, body: dict) -> JSONResponse:
    return JSONResponse(status_code=status, content=body)


@router.post("/webhooks/github")
async def github_webhook(
    request: Request,
    engine: ArchIntelEngine = Depends(get_engine),
    queue: InProcessJobQueue = Depends(get_job_queue),
) -> JSONResponse:
    body = await request.body()
    event = request.headers.get("X-GitHub-Event", "")
    sig = request.headers.get("X-Hub-Signature-256")
    secret = engine.settings.github_webhook_secret

    if not secret:
        return _json(503, {"error": {"code": "webhook_not_configured",
                                     "message": "GITHUB_WEBHOOK_SECRET is not set"}})
    if not verify_signature(secret, body, sig):
        log.warning("webhook.bad_signature", gh_event=event)  # audited
        return _json(401, {"error": {"code": "invalid_signature",
                                     "message": "signature verification failed"}})

    if event == "ping":
        return _json(200, {"ok": True, "pong": True})
    if event == "pull_request":
        return _json(200, {"ok": True, "reindex": False, "reason": "pull_request noted"})
    if event != "push":
        return _json(200, {"ok": True, "reason": f"ignored event {event!r}"})

    payload = json.loads(body)
    records = engine.list_indexed()

    def find(repo_url: str):
        return next((r for r in records if _norm(r.repo_url) == _norm(repo_url)), None)

    decision = decide_push(
        payload,
        is_registered=lambda url, _branch: find(url) is not None,
        tracked_branch_of=lambda url: (find(url).ref if find(url) else None),
    )
    if not decision.should_reindex:
        return _json(200, {"ok": True, "reindex": False, "reason": decision.reason})

    rec = find(decision.repo_url or "")
    if rec is None:
        return _json(200, {"ok": True, "reindex": False, "reason": "repo not registered"})
    if rec.repo_id in _inflight:
        log.info("webhook.coalesced", repo_id=rec.repo_id, after=decision.after)
        return _json(200, {"ok": True, "reindex": False,
                           "reason": "coalesced (re-index already pending)"})

    _inflight.add(rec.repo_id)
    inner = make_index_job(engine, rec.repo_url, rec.ref, True)  # force: content changed

    def job() -> object:
        try:
            return inner()
        finally:
            _inflight.discard(rec.repo_id)

    queue.submit(rec.repo_id, job)
    log.info("webhook.reindex", repo_id=rec.repo_id, ref=decision.ref, after=decision.after,
             reindex_reason="webhook")
    return _json(202, {"ok": True, "reindex": True, "repo_id": rec.repo_id,
                       "ref": decision.ref, "reindex_reason": "webhook"})
