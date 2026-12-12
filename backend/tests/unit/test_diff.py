"""Unit tests for diff parsing, overlay, blast radius, and webhook gating (Phase 9)."""

from __future__ import annotations

from archintel.core.diff.blast import blast_radius
from archintel.core.diff.gapdelta import compute_gap_delta
from archintel.core.diff.overlay import build_overlay
from archintel.core.diff.parser import parse_unified_diff
from archintel.core.graph.builder import Edge, NodeMetrics
from archintel.core.graph.store import GraphStore
from archintel.core.models.chunk import Chunk, ChunkType, Language
from archintel.core.models.diff import ChangeStatus
from archintel.core.webhook.handler import decide_push, verify_signature

SAMPLE_DIFF = """diff --git a/app/auth.py b/app/auth.py
--- a/app/auth.py
+++ b/app/auth.py
@@ -10,3 +10,4 @@ def verify(token):
 def verify(token):
     check(token)
-    return ok
+    return better_ok
+    audit(token)
diff --git a/app/new.py b/app/new.py
--- /dev/null
+++ b/app/new.py
@@ -0,0 +1,2 @@
+def brand_new():
+    return 1
"""


def test_parse_unified_diff():
    files = parse_unified_diff(SAMPLE_DIFF)
    assert {f.path for f in files} == {"app/auth.py", "app/new.py"}
    auth = next(f for f in files if f.path == "app/auth.py")
    assert auth.additions == 2 and auth.deletions == 1
    new = next(f for f in files if f.path == "app/new.py")
    assert new.is_new and new.additions == 2


def _node(sp, cid, file, s, e, **kw):
    return {"chunk_id": cid, "symbol_path": sp, "name": sp.split(".")[-1], "file": file,
            "start_line": s, "end_line": e, "has_test": kw.get("has_test", False),
            "type": "function"}


def test_overlay_classifies_changed_and_added():
    base_nodes = [_node("app.auth.verify", "c1", "app/auth.py", 10, 12)]
    head_files = {
        "app/auth.py": (
            "def verify(token):\n    check(token)\n    return better_ok\n    audit(token)\n"
        ),
        "app/new.py": "def brand_new():\n    return 1\n",
    }
    files = parse_unified_diff(SAMPLE_DIFF)
    overlay = build_overlay("r", files, base_nodes, head_files)
    statuses = {(c.symbol_path, c.status) for c in overlay.changes}
    assert ("app.auth.verify", ChangeStatus.CHANGED) in statuses
    assert any(c.status is ChangeStatus.ADDED and "brand_new" in c.symbol_path
               for c in overlay.changes)
    assert overlay.stats.files_changed == 2


def _chunk(sp, ctype=ChunkType.FUNCTION):
    return Chunk(chunk_id=sp, repo_id="r", type=ctype, name=sp.split(".")[-1], file="m.py",
                 language=Language.PYTHON, code="...", symbol_path=sp, start_line=1, end_line=3,
                 content_hash="h" + sp)


def test_blast_radius_walks_callers(tmp_path):
    store = GraphStore(str(tmp_path / "g.db"))
    target, caller, indirect = _chunk("m.target"), _chunk("m.caller"), _chunk("m.top")
    metrics = {c.chunk_id: NodeMetrics(0, 0, 0.0) for c in (target, caller, indirect)}
    # top -> caller -> target  (callers of target = caller; of caller = top)
    edges = [Edge("m.caller", "m.target"), Edge("m.top", "m.caller")]
    store.replace_repo("r", [target, caller, indirect], edges, metrics)
    br = blast_radius(store, "r", ["m.target"])
    assert "m.caller" in br.direct_callers
    assert "m.top" in br.indirect_callers
    assert "m.caller" in br.untested_callers  # no has_test


def test_gap_delta_introduces_untested_for_added(tmp_path, monkeypatch):
    # exercises `untested`, which is experimental (off by default) since the v2 benchmark
    monkeypatch.setenv("GAP_EXPERIMENTAL_DETECTORS", "1")
    store = GraphStore(str(tmp_path / "g.db"))
    # diff adds a brand-new exported function → should introduce an `untested` gap
    files = parse_unified_diff(SAMPLE_DIFF)
    head_files = {
        "app/auth.py": "def verify(token):\n    return 1\n",
        "app/new.py": "def brand_new():\n    return 1\n",
    }
    overlay = build_overlay("r", files, [], head_files)
    delta = compute_gap_delta("r", overlay, base_gaps=[], graph=store)
    assert any(g.type.value == "untested" and "brand_new" in g.title
               for g in delta.introduced)


# ── webhook ──
def test_verify_signature():
    secret, body = "s3cret", b'{"a":1}'
    import hashlib
    import hmac
    good = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_signature(secret, body, good)
    assert not verify_signature(secret, body, "sha256=deadbeef")
    assert not verify_signature(secret, body, None)
    assert not verify_signature("", body, good)


def test_decide_push_gating():
    payload = {"repository": {"html_url": "https://github.com/o/r"},
               "ref": "refs/heads/main", "after": "abc123"}
    yes = decide_push(payload, lambda u, b: True, lambda u: "main")
    assert yes.should_reindex and yes.reason == "webhook" and yes.ref == "main"
    # unregistered
    no = decide_push(payload, lambda u, b: False, lambda u: None)
    assert not no.should_reindex
    # tracking a different branch
    other = decide_push(payload, lambda u, b: True, lambda u: "develop")
    assert not other.should_reindex
    # branch deletion (after = all zeros)
    deleted = decide_push({**payload, "after": "0" * 40}, lambda u, b: True, lambda u: "main")
    assert not deleted.should_reindex


# ── pure insertions (found while recording the README demo) ──
_FN = "def _render(ctx):\n    rv = render()\n    send()\n    return rv\n"


def _overlay_for(diff_text: str):
    from archintel.core.diff.overlay import build_overlay
    from archintel.core.diff.parser import parse_unified_diff

    nodes = [{"chunk_id": "c1", "symbol_path": "m._render", "name": "_render",
              "file": "m.py", "start_line": 1, "end_line": 4}]
    return build_overlay("r", parse_unified_diff(diff_text), nodes, {})


def test_pure_insertion_inside_function_marks_it_changed():
    diff = ("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -2,2 +2,4 @@\n"
            "     rv = render()\n+    if strip:\n+        rv = rv.strip()\n     send()\n")
    assert _overlay_for(diff).affected_base_ids == ["c1"]


def test_new_top_level_function_after_another_does_not_blame_it():
    diff = ("diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -4,0 +5,4 @@\n"
            "+\n+\n+def other():\n+    return 2\n")
    assert _overlay_for(diff).affected_base_ids == []
