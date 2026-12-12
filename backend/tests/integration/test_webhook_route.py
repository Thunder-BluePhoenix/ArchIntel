"""Route-level test for the GitHub webhook (docs/18) — signature + gating end to end."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from archintel.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "topsecret")
    from archintel.config import get_settings
    get_settings.cache_clear()
    from archintel import deps
    deps.get_engine.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()
    deps.get_engine.cache_clear()


def _sig(body: bytes) -> str:
    return "sha256=" + hmac.new(b"topsecret", body, hashlib.sha256).hexdigest()


def test_ping_valid_signature(client):
    body = json.dumps({"zen": "hi"}).encode()
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": _sig(body)})
    assert r.status_code == 200 and r.json()["pong"] is True


def test_forged_signature_rejected(client):
    body = json.dumps({"zen": "hi"}).encode()
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": "sha256=bad"})
    assert r.status_code == 401


def test_push_unregistered_repo_ignored(client):
    push = json.dumps({"repository": {"html_url": "https://github.com/o/unknown"},
                       "ref": "refs/heads/main", "after": "abc"}).encode()
    r = client.post("/api/v1/webhooks/github", content=push,
                    headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": _sig(push)})
    assert r.status_code == 200 and r.json()["reindex"] is False


# ── Per-repo secret override with a master key configured (docs/18 §18.5) ──────────


class _RecordingQueue:
    """Stands in for the job queue so an accepted push does not start a real re-index."""

    def __init__(self) -> None:
        self.submitted: list[str] = []

    def submit(self, key: str, fn) -> str:  # noqa: ANN001
        self.submitted.append(key)
        return f"job-{key}"


@pytest.fixture
def keyed(settings):
    """App wired to a temp engine with ARCHINTEL_SECRET_KEY set and one registered repo."""
    from archintel import deps
    from archintel.api import routes_webhooks
    from archintel.core.engine import ArchIntelEngine
    from archintel.core.models.repo import RepoRecord
    from tests.conftest import FakeLLM

    keyed_settings = settings.model_copy(update={
        "github_webhook_secret": "topsecret",
        "archintel_secret_key": "master-key-for-tests",
    })
    eng = ArchIntelEngine(keyed_settings, llm=FakeLLM())
    eng.registry.upsert(RepoRecord(
        repo_id="o__r", repo_url="https://github.com/o/r", owner="o", name="r",
        ref="main", embedding_model="local",
    ))
    queue = _RecordingQueue()
    app.dependency_overrides[deps.get_engine] = lambda: eng
    app.dependency_overrides[deps.get_job_queue] = lambda: queue
    routes_webhooks._inflight.clear()
    yield TestClient(app), eng, queue
    app.dependency_overrides.clear()
    routes_webhooks._inflight.clear()


def _push_body() -> bytes:
    return json.dumps({"repository": {"html_url": "https://github.com/o/r"},
                       "ref": "refs/heads/main", "before": "aaa", "after": "bbb"}).encode()


def test_signed_push_with_master_key_and_matching_repo_secret_reindexes(keyed):
    client, eng, queue = keyed
    r = client.put("/api/v1/repos/o__r/webhook-secret", json={"secret": "topsecret"})
    assert r.status_code == 200 and r.json()["has_secret"] is True

    body = _push_body()
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": _sig(body)})
    assert r.status_code == 202, r.text
    assert r.json()["reindex"] is True
    assert queue.submitted == ["o__r"]


def test_signed_push_with_master_key_but_wrong_repo_secret_rejected(keyed):
    client, eng, queue = keyed
    r = client.put("/api/v1/repos/o__r/webhook-secret", json={"secret": "a-different-secret"})
    assert r.status_code == 200

    body = _push_body()  # signed with the global secret, not the per-repo one
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": _sig(body)})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_signature"
    assert queue.submitted == []
