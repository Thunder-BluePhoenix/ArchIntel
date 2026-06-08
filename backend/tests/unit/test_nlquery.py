"""Unit tests for NL graph-query interpretation (docs/19, Phase 10)."""

from __future__ import annotations

from archintel.core.graph.nlquery import interpret

NODES = [
    {"name": "verify_token", "symbol_path": "app.auth.verify_token", "centrality": 0.9},
    {"name": "lookup_user", "symbol_path": "app.db.lookup_user", "centrality": 0.4},
    {"name": "router", "symbol_path": "app.web.router", "centrality": 0.7},
]


def test_dependency_intent_in_direction():
    i = interpret("what depends on verify_token?", NODES)
    assert i.intent == "DEPENDENCY"
    assert i.direction == "in"
    assert i.focus == "app.auth.verify_token"


def test_callees_intent_out_direction():
    i = interpret("what does verify_token call?", NODES)
    assert i.intent == "CALLEES"
    assert i.direction == "out"


def test_centrality_intent_no_focus():
    i = interpret("what are the most central components?", NODES)
    assert i.intent == "CENTRALITY"
    assert i.focus is None
    assert i.level == "symbol"


def test_full_intent_module_level():
    i = interpret("give me an architecture overview", NODES)
    assert i.intent == "FULL"
    assert i.level == "module"


def test_depth_inference():
    assert interpret("what directly depends on router", NODES).depth == 1
    assert interpret("what transitively depends on router", NODES).depth == 3


def test_unknown_focus_needs_confirmation():
    i = interpret("what depends on nonexistent_thing_xyz", NODES)
    assert i.focus is None
    assert i.needs_confirmation
