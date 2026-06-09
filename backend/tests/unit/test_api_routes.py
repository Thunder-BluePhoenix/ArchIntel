"""Unit tests for API-route extraction + cross-repo api_endpoint edges (docs/13 §13.4)."""

from __future__ import annotations

from archintel.core.api_routes import extract_routes, normalize_route, routes_match
from archintel.core.multirepo.crossedges import detect_cross_edges


def test_extract_provided_python():
    code = '@router.get("/api/users/{id}")\ndef get_user(id):\n    return db.find(id)\n'
    provided, consumed = extract_routes(code)
    assert "/api/users/*" in provided
    assert consumed == []


def test_extract_consumed_js():
    code = 'async function load() { const r = await fetch("/api/users/42?x=1"); return r.json(); }'
    provided, consumed = extract_routes(code)
    assert "/api/users/42" in consumed


def test_extract_axios_and_url_field():
    assert "/api/orders" in extract_routes('axios.post("/api/orders", body)')[1]
    assert "/api/items" in extract_routes('const cfg = { url: "https://h.com/api/items" }')[1]


def test_normalize_and_match():
    assert normalize_route("https://api.co/v1/users/{id}?q=1") == "/v1/users/*"
    assert normalize_route("./relative/asset.png") is None
    assert routes_match("/api/users/42", "/api/users/*")
    assert not routes_match("/api/users", "/api/users/*")


def _node(name, *, provided=None, consumed=None):
    import json
    return {"name": name, "symbol_path": f"m.{name}",
            "provided_routes": json.dumps(provided or []),
            "consumed_routes": json.dumps(consumed or [])}


def test_cross_repo_api_endpoint_edge():
    members = {
        "frontend": {"name": "org/frontend",
                     "nodes": [_node("loadUsers", consumed=["/api/users/42"])]},
        "backend": {"name": "org/backend",
                    "nodes": [_node("get_user", provided=["/api/users/*"])]},
    }
    edges = detect_cross_edges(members)
    api = [e for e in edges if e.kind == "api_endpoint"]
    assert api and api[0].source_repo_id == "frontend" and api[0].target_repo_id == "backend"
    assert "/api/users/42" in api[0].evidence


def test_no_edge_within_same_repo():
    members = {
        "solo": {"name": "org/solo", "nodes": [
            _node("serve", provided=["/api/x"]),
            _node("call", consumed=["/api/x"]),
        ]},
    }
    assert [e for e in detect_cross_edges(members) if e.kind == "api_endpoint"] == []
