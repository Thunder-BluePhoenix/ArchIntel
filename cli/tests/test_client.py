"""Unit tests for the CLI client helpers (mode-agnostic logic)."""

from __future__ import annotations

import pytest

from archintel_cli.client import CliError, _dispatch, resolve_repo
from archintel_cli.render import graph_to_dot


class FakeClient:
    def __init__(self, repos):
        self._repos = repos

    def list_repos(self):
        return self._repos


REPOS = [
    {"repo_id": "abc123", "owner": "pallets", "name": "flask"},
    {"repo_id": "def456", "owner": "psf", "name": "requests"},
]


def test_resolve_by_id():
    assert resolve_repo(FakeClient(REPOS), "abc123") == "abc123"


def test_resolve_by_name_and_owner_name():
    assert resolve_repo(FakeClient(REPOS), "flask") == "abc123"
    assert resolve_repo(FakeClient(REPOS), "psf/requests") == "def456"
    assert resolve_repo(FakeClient(REPOS), "FLASK") == "abc123"  # case-insensitive


def test_resolve_unknown_and_empty():
    with pytest.raises(CliError, match="no indexed repo matches"):
        resolve_repo(FakeClient(REPOS), "django")
    with pytest.raises(CliError, match="no repos indexed"):
        resolve_repo(FakeClient([]), "anything")


def test_resolve_ambiguous():
    dupes = [
        {"repo_id": "a1", "owner": "x", "name": "dup"},
        {"repo_id": "b2", "owner": "y", "name": "dup"},
    ]
    with pytest.raises(CliError, match="ambiguous"):
        resolve_repo(FakeClient(dupes), "dup")


def test_dispatch_token_and_done():
    tokens: list[str] = []
    assert _dispatch("token", ['{"delta": "hi"}'], tokens.append) is None
    assert tokens == ["hi"]
    done = _dispatch("done", ['{"answer": "x", "citations": []}'], tokens.append)
    assert done == {"answer": "x", "citations": []}


def test_dispatch_error_raises():
    with pytest.raises(CliError, match="boom"):
        _dispatch("error", ['{"message": "boom"}'], lambda _d: None)


def test_graph_to_dot():
    sl = {
        "nodes": [{"id": "a", "name": "a", "type": "function"},
                  {"id": "ext:os.path", "name": "os.path", "type": "external"}],
        "edges": [{"source": "a", "target": "ext:os.path", "external": True}],
    }
    dot = graph_to_dot(sl)
    assert dot.startswith("digraph archintel {")
    assert "ellipse" in dot  # external node shape
    assert "style=dashed" in dot  # external edge


def test_blast_report_splits_library_code_from_tests():
    from rich.console import Console

    from archintel_cli.render import blast_report

    resp = {
        "diff_stats": {"files_changed": 1, "additions": 3, "deletions": 1},
        "blast_radius": {
            "direct_callers": ["src.pkg.templating.render_template"],
            "indirect_callers": ["src.pkg.views.index", "tests.test_templating.test_render"],
        },
        "gap_delta": {"introduced": [{"title": "`x` is undocumented"}], "resolved": []},
    }
    con = Console(record=True, width=120)
    con.print(blast_report(resp))
    out = con.export_text()
    assert "3 symbols (1 direct, 2 transitive)" in out
    assert "code that calls it (2)" in out and "Tests that exercise it: 1" in out
    assert "test_render" in out
    assert "+1 introduced" in out
