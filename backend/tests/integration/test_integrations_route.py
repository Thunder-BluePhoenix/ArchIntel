"""Integration-token storage round trip (routes_integrations + IntegrationStore + crypto)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from archintel.api.routes_integrations import get_token
from archintel.main import app


@pytest.fixture
def client_and_engine(engine, monkeypatch):
    from archintel import deps

    monkeypatch.setenv("ARCHINTEL_MASTER_KEY", "integration-master-key")
    app.dependency_overrides[deps.get_engine] = lambda: engine
    yield TestClient(app), engine
    app.dependency_overrides.clear()


def test_store_and_read_back_integration_token(client_and_engine):
    client, engine = client_and_engine
    r = client.put("/api/v1/settings/integrations/github", json={"token": "  ghp_example123  "})
    assert r.status_code == 200 and r.json() == {"name": "github", "configured": True}

    # Encrypted at rest, decrypts back to the (stripped) plaintext.
    stored = engine.integrations.get_enc("github")
    assert isinstance(stored, str) and "ghp_example123" not in stored
    assert get_token("github", engine) == "ghp_example123"

    listed = client.get("/api/v1/settings/integrations").json()
    assert listed["configured"] == ["github"]


def test_wrong_master_key_cannot_read_token(client_and_engine, monkeypatch):
    client, engine = client_and_engine
    client.put("/api/v1/settings/integrations/linear", json={"token": "lin_abc"})
    monkeypatch.setenv("ARCHINTEL_MASTER_KEY", "some-other-key")
    assert get_token("linear", engine) is None


def test_store_refused_without_master_key(client_and_engine, monkeypatch):
    client, _ = client_and_engine
    monkeypatch.delenv("ARCHINTEL_MASTER_KEY")
    r = client.put("/api/v1/settings/integrations/github", json={"token": "x"})
    assert r.status_code == 503
