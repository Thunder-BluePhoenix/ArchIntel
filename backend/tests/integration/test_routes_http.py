"""HTTP-level tests (FastAPI TestClient) for the newer endpoints — exercises routing,
serialization, and the error envelope, not just the engine (docs/05)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    # point the app's singleton engine at temp storage + the local hash embedder
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "ai.db"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("REPO_CACHE_DIR", str(tmp_path / "repos"))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    from archintel import deps
    from archintel.config import get_settings
    get_settings.cache_clear()
    deps.get_engine.cache_clear()
    from archintel.main import app
    yield TestClient(app)
    get_settings.cache_clear()
    deps.get_engine.cache_clear()


def _index(client: TestClient, path: Path) -> str:
    # index synchronously via the engine behind the app, then confirm via HTTP
    from archintel import deps
    rec = deps.get_engine().index(str(path))
    return rec.repo_id


@pytest.fixture
def sample(tmp_path):
    d = tmp_path / "svc"
    d.mkdir()
    (d / "app.py").write_text(
        '"""App."""\n\n'
        "def handler(req):\n    return route(req)\n\n\n"
        "def route(req):\n    return 1\n"
    )
    return d


def test_repos_and_status(client, sample):
    rid = _index(client, sample)
    r = client.get("/api/v1/repos")
    assert r.status_code == 200 and any(x["repo_id"] == rid for x in r.json())
    s = client.get(f"/api/v1/repo-status/{rid}")
    assert s.status_code == 200 and s.json()["state"] == "ready"
    # quality metrics surfaced on status (docs/21)
    assert s.json()["chunk_quality_metrics"] is not None


def test_providers_endpoint(client):
    r = client.get("/api/v1/providers")
    assert r.status_code == 200
    body = r.json()
    assert {p["name"] for p in body["providers"]} >= {"claude", "groq", "gemini", "ollama"}
    assert "groq" in body["active"]


def test_cost_endpoints(client, sample):
    rid = _index(client, sample)
    assert client.get("/api/v1/cost/summary").status_code == 200
    rep = client.get(f"/api/v1/cost/repo/{rid}")
    assert rep.status_code == 200 and rep.json()["repo_id"] == rid


def test_graph_query_endpoint(client, sample):
    rid = _index(client, sample)
    r = client.post("/api/v1/graph-query",
                    json={"repo_id": rid, "question": "what depends on route?"})
    assert r.status_code == 200
    assert r.json()["interpretation"]["intent"] == "DEPENDENCY"


def test_repo_groups_endpoints(client, sample, tmp_path):
    rid = _index(client, sample)
    r = client.post("/api/v1/repo-groups", json={"name": "g", "member_repo_ids": [rid]})
    assert r.status_code == 200
    gid = r.json()["group_id"]
    assert client.get(f"/api/v1/repo-groups/{gid}").status_code == 200
    assert client.get(f"/api/v1/repo-groups/{gid}/graph").status_code == 200
    assert client.get(f"/api/v1/repo-groups/{gid}/gaps").status_code == 200


def test_diff_chat_endpoint_validation(client, sample):
    rid = _index(client, sample)
    # no diff/base/head/pr_url → engine raises ValueError → 4xx envelope (not a 500)
    r = client.post("/api/v1/diff-chat", json={"repo_id": rid, "message": "review"})
    assert r.status_code >= 400
    assert "error" in r.json()


def test_unknown_repo_returns_404_envelope(client):
    r = client.get("/api/v1/repo-status/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"]
