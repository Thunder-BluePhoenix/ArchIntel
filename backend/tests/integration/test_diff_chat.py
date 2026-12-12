"""Integration test: diff-aware chat over a real two-commit git repo (docs/16, Phase 9)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.diff import ChangeStatus, DiffChatRequest


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True,
                          check=True).stdout.strip()


def test_diff_chat_blast_and_gap_delta(engine: ArchIntelEngine, tmp_path: Path, monkeypatch):
    # exercises `untested`, which is experimental (off by default) since the v2 benchmark
    monkeypatch.setenv("GAP_EXPERIMENTAL_DETECTORS", "1")
    repo = tmp_path / "demo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    (repo / "app.py").write_text("def existing():\n    return 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")

    # index at BASE (brand_new doesn't exist yet)
    rec = engine.index(str(repo))

    # head: add a new, untested, exported function
    (repo / "app.py").write_text(
        "def existing():\n    return 1\n\n\ndef brand_new(x):\n    return x + 1\n"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "add brand_new")
    head = _git(repo, "rev-parse", "HEAD")

    resp = engine.diff_chat(DiffChatRequest(
        repo_id=rec.repo_id, message="What does this change add?", base=base, head=head,
    ))
    assert resp.diff_stats.files_changed >= 1
    assert resp.answer  # FakeLLM echoes context
    # the new exported function should surface as an introduced `untested` gap
    assert any(g.type.value == "untested" and "brand_new" in g.title
               for g in resp.gap_delta.introduced)
    # and brand_new should appear as an ADDED citation
    assert any(c.change_status is ChangeStatus.ADDED and "brand_new" in c.symbol_path
               for c in resp.citations)
