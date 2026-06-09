"""Cross-repo edge inference (docs/13 §13.4).

Heuristic — no cross-repo name *resolution*, just inferred dependencies between services in
a group. Two signals from the persisted graph nodes:
  • shared_symbol — the same distinctive symbol name defined in ≥2 members (a shared contract)
  • http_call    — a member makes an I/O call whose target name references another member
Confidence is deliberately modest; these are leads for a reviewer, not verdicts.
"""

from __future__ import annotations

import json

from archintel.core.api_routes import routes_match
from archintel.core.models.group import CrossRepoEdge

# names too generic to be a meaningful shared contract
_COMMON = {"__init__", "main", "run", "get", "post", "handle", "setup", "init", "create", "update"}


def _json_list(node: dict, key: str) -> list[str]:
    raw = node.get(key)
    if isinstance(raw, str):
        try:
            return list(json.loads(raw))
        except json.JSONDecodeError:
            return []
    return list(raw or [])


def _api_endpoint_edges(members: dict[str, dict]) -> list[CrossRepoEdge]:
    """Link a repo that *calls* an API path to the repo that *serves* it (frontend↔backend).

    Pure path-matching — no configured HTTP link. `fetch("/api/users/42")` in repo A matches
    `@router.get("/api/users/{id}")` in repo B → an `api_endpoint` edge A→B.
    """
    # provider index: normalized served route → [(repo_id, serving symbol)]
    providers: list[tuple[str, str, str]] = []  # (route, repo_id, name)
    for rid, m in members.items():
        for n in m["nodes"]:
            for route in _json_list(n, "provided_routes"):
                providers.append((route, rid, n.get("name", "")))

    edges: list[CrossRepoEdge] = []
    for rid, m in members.items():
        for n in m["nodes"]:
            for called in _json_list(n, "consumed_routes"):
                for route, prid, served_by in providers:
                    if prid != rid and routes_match(called, route):
                        ev = f"`{n.get('name')}` calls `{called}` → served by `{served_by}`"
                        edges.append(CrossRepoEdge(
                            source_repo_id=rid, target_repo_id=prid, kind="api_endpoint",
                            confidence=0.7, evidence=ev,
                        ))
                        break  # one edge per consumed route is enough
    return edges


def detect_cross_edges(members: dict[str, dict]) -> list[CrossRepoEdge]:
    """`members` maps repo_id → {"name": str, "nodes": list[node dict]}."""
    edges: list[CrossRepoEdge] = list(_api_endpoint_edges(members))

    # ── shared_symbol ──
    sym_owners: dict[str, set[str]] = {}
    for rid, m in members.items():
        for n in m["nodes"]:
            name = n.get("name", "")
            if len(name) > 3 and name not in _COMMON and not name.startswith("_"):
                sym_owners.setdefault(name, set()).add(rid)
    for name, owners in sym_owners.items():
        if len(owners) >= 2:
            ow = sorted(owners)
            for i in range(len(ow)):
                for j in range(i + 1, len(ow)):
                    edges.append(CrossRepoEdge(
                        source_repo_id=ow[i], target_repo_id=ow[j], kind="shared_symbol",
                        confidence=0.4, evidence=f"shared symbol `{name}`",
                    ))

    # ── http_call: a member's external call references another member's name token ──
    name_token = {rid: m["name"].split("/")[-1].lower() for rid, m in members.items()}
    for rid, m in members.items():
        for n in m["nodes"]:
            calls = _external_calls(n)
            blob = " ".join(calls).lower()
            for other_id, token in name_token.items():
                if other_id != rid and token and token in blob:
                    edges.append(CrossRepoEdge(
                        source_repo_id=rid, target_repo_id=other_id, kind="http_call",
                        confidence=0.3, evidence=f"`{n.get('name')}` calls out referencing {token}",
                    ))
    return _dedupe(edges)


def _external_calls(node: dict) -> list[str]:
    raw = node.get("external_calls")
    if isinstance(raw, str):
        try:
            return list(json.loads(raw))
        except json.JSONDecodeError:
            return []
    return list(raw or [])


def _dedupe(edges: list[CrossRepoEdge]) -> list[CrossRepoEdge]:
    seen: set[tuple] = set()
    out: list[CrossRepoEdge] = []
    for e in edges:
        key = (e.source_repo_id, e.target_repo_id, e.kind, e.evidence)
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out
