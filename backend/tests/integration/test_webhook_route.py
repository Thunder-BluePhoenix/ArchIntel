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
