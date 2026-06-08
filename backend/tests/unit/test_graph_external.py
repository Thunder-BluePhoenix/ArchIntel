"""Unit test for external-call overlay in the symbol graph slice (docs/05 §5.6)."""

from __future__ import annotations

from archintel.core.graph.builder import Edge, NodeMetrics
from archintel.core.graph.slice import build_slice
from archintel.core.graph.store import GraphStore
from archintel.core.models.chunk import Chunk, ChunkType, Language


def _chunk(sp, external=None):
    return Chunk(
        chunk_id=sp, repo_id="r", type=ChunkType.FUNCTION, name=sp.split(".")[-1],
        file="m.py", language=Language.PYTHON, code="...", symbol_path=sp,
        start_line=1, end_line=3, content_hash="h" + sp, external_calls=external or [],
    )


def test_external_overlay_only_when_requested(tmp_path):
    store = GraphStore(str(tmp_path / "g.db"))
    caller = _chunk("m.fetch", external=["requests.get"])
    callee = _chunk("m.helper")
    metrics = {
        "m.fetch": NodeMetrics(0, 1, 0.5),
        "m.helper": NodeMetrics(1, 0, 0.5),
    }
    store.replace_repo("r", [caller, callee], [Edge("m.fetch", "m.helper")], metrics)

    plain = build_slice(store, "r", level="symbol", include_external=False)
    assert not any(n.type == "external" for n in plain.nodes)

    ext = build_slice(store, "r", level="symbol", include_external=True)
    ext_nodes = [n for n in ext.nodes if n.type == "external"]
    assert any(n.id == "ext:requests.get" for n in ext_nodes)
    assert any(e.external and e.target == "ext:requests.get" for e in ext.edges)
    assert ext.stats["external_node_count"] >= 1
