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
from pydantic import BaseModel

from archintel.core.crypto import decrypt, encrypt
from archintel.core.engine import ArchIntelEngine
from archintel.core.webhook.handler import check_ip_allowlist, decide_push, verify_signature
from archintel.deps import get_engine, get_job_queue
from archintel.jobs.index_job import make_index_job
from archintel.jobs.queue import InProcessJobQueue

router = APIRouter()
log = structlog.get_logger("archintel.webhook")

_inflight: set[str] = set()  # repo_ids with a re-index pending/running (coalescing)


class WebhookSecretRequest(BaseModel):
    secret: str


class WebhookSecretStatus(BaseModel):
    repo_id: str
    has_secret: bool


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
    client_ip = (request.client.host if request.client else None)

    # ── IP allowlist (docs/18 §18.5) ──
    allowlist = engine.settings.webhook_ip_allowlist
    if not check_ip_allowlist(client_ip, allowlist):
        log.warning("webhook.ip_blocked", client_ip=client_ip)
        return _json(403, {"error": {"code": "ip_not_allowed",
                                     "message": "source IP not in allowlist"}})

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

    # ── per-repo secret override (docs/18 §18.5): validate against repo-specific secret ──
    master_key = engine.settings.archintel_secret_key
    if master_key:
        secret_enc = engine._registry.get_webhook_secret_enc(rec.repo_id)
        if secret_enc:
            try:
                repo_secret = decrypt(secret_enc, master_key)
                if not verify_signature(repo_secret, body, sig):
                    log.warning("webhook.bad_per_repo_signature", repo_id=rec.repo_id)
                    return _json(401, {"error": {
                        "code": "invalid_signature",
                        "message": "per-repo signature verification failed",
                    }})
            except ValueError:
                log.warning("webhook.secret_decrypt_failed", repo_id=rec.repo_id)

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
    log.info("webhook.reindex", repo_id=rec.repo_id, ref=decision.ref,
             before=decision.before, after=decision.after, reindex_reason="webhook")
    return _json(202, {"ok": True, "reindex": True, "repo_id": rec.repo_id,
                       "ref": decision.ref, "before": decision.before,
                       "after": decision.after, "reindex_reason": "webhook"})


# ── Per-repo webhook secret management (docs/18 §18.3) ──────────────────────


@router.get("/repos/{repo_id}/webhook-secret", response_model=WebhookSecretStatus)
def get_webhook_secret_status(
    repo_id: str,
    engine: ArchIntelEngine = Depends(get_engine),
) -> WebhookSecretStatus:
    """Returns whether a per-repo webhook secret is set (never returns the plaintext)."""
    if engine.registry.get(repo_id) is None:
        return JSONResponse(  # type: ignore[return-value]
            status_code=404,
            content={"error": {"code": "repo_not_found", "message": "repo not found"}},
        )
    enc = engine.registry.get_webhook_secret_enc(repo_id)
    return WebhookSecretStatus(repo_id=repo_id, has_secret=enc is not None)


@router.put("/repos/{repo_id}/webhook-secret", response_model=WebhookSecretStatus)
def set_webhook_secret(
    repo_id: str,
    body: WebhookSecretRequest,
    engine: ArchIntelEngine = Depends(get_engine),
) -> WebhookSecretStatus:
    """Encrypt and store a per-repo webhook secret. Requires ARCHINTEL_SECRET_KEY to be set."""
    if engine.registry.get(repo_id) is None:
        return JSONResponse(  # type: ignore[return-value]
            status_code=404,
            content={"error": {"code": "repo_not_found", "message": "repo not found"}},
        )
    master_key = engine.settings.archintel_secret_key
    if not master_key:
        return JSONResponse(  # type: ignore[return-value]
            status_code=503,
            content={"error": {
                "code": "encryption_not_configured",
                "message": "ARCHINTEL_SECRET_KEY must be set to store per-repo secrets",
            }},
        )
    if not body.secret.strip():
        return JSONResponse(  # type: ignore[return-value]
            status_code=422,
            content={"error": {"code": "invalid_secret", "message": "secret must not be empty"}},
        )
    enc = encrypt(body.secret, master_key)
    engine.registry.set_webhook_secret(repo_id, enc)
    log.info("webhook.secret_set", repo_id=repo_id)
    return WebhookSecretStatus(repo_id=repo_id, has_secret=True)


@router.delete("/repos/{repo_id}/webhook-secret")
def delete_webhook_secret(
    repo_id: str,
    engine: ArchIntelEngine = Depends(get_engine),
) -> JSONResponse:
    """Remove the per-repo webhook secret (falls back to global GITHUB_WEBHOOK_SECRET)."""
    if engine.registry.get(repo_id) is None:
        return _json(404, {"error": {"code": "repo_not_found", "message": "repo not found"}})
    engine.registry.delete_webhook_secret(repo_id)
    log.info("webhook.secret_deleted", repo_id=repo_id)
    return _json(200, {"ok": True, "repo_id": repo_id, "has_secret": False})
