"""Unit tests for the call graph: resolver + builder (docs/06 §6.4)."""

from __future__ import annotations

from archintel.core.graph.builder import build_call_graph
from archintel.core.graph.resolver import resolve_call
from archintel.core.graph.symbols import SymbolIndex
from archintel.core.models.chunk import Chunk, ChunkType, Language


def mk(
    name: str, *, file: str, symbol_path: str, ctype: ChunkType = ChunkType.FUNCTION,
    calls: list[str] | None = None, imports: list[str] | None = None,
) -> Chunk:
    return Chunk(
        chunk_id=symbol_path,  # use symbol_path as id for readable assertions
        repo_id="r",
        type=ctype,
        name=name,
        file=file,
        language=Language.PYTHON,
        code=f"def {name}(): ...",
        symbol_path=symbol_path,
        start_line=1,
        end_line=3,
        content_hash="h" + name,
        raw_call_sites=calls or [],
        imports=imports or [],
    )


def test_same_file_call_resolves_high_confidence():
    a = mk("a", file="m.py", symbol_path="m.a", calls=["b"])
    b = mk("b", file="m.py", symbol_path="m.b")
    idx = SymbolIndex.build([a, b])
    res = resolve_call("b", a, idx)
    assert res is not None and res.target_id == "m.b"
    assert res.confidence >= 0.85  # same-file


def test_recursion_resolves_to_self():
    f = mk("f", file="m.py", symbol_path="m.f", calls=["f"])
    idx = SymbolIndex.build([f])
    res = resolve_call("f", f, idx)
    assert res is not None and res.target_id == "m.f"
    assert res.confidence >= 0.95


def test_ambiguous_name_is_skipped():
    caller = mk("c", file="caller.py", symbol_path="caller.c", calls=["parse"])
    p1 = mk("parse", file="a.py", symbol_path="a.parse")
    p2 = mk("parse", file="b.py", symbol_path="b.parse")
    idx = SymbolIndex.build([caller, p1, p2])
    # two defs of `parse`, caller imports neither → ambiguous → unresolved (precision)
    assert resolve_call("parse", caller, idx) is None


def test_imports_disambiguate():
    caller = mk("c", file="caller.py", symbol_path="caller.c", calls=["parse"],
                imports=["from a import parse"])
    p1 = mk("parse", file="a.py", symbol_path="a.parse")
    p2 = mk("parse", file="b.py", symbol_path="b.parse")
    idx = SymbolIndex.build([caller, p1, p2])
    res = resolve_call("parse", caller, idx)
    assert res is not None and res.target_id == "a.parse"


def test_instantiate_kind_for_class_target():
    user = mk("use", file="m.py", symbol_path="m.use", calls=["Widget"])
    widget = mk("Widget", file="m.py", symbol_path="m.Widget", ctype=ChunkType.CLASS)
    idx = SymbolIndex.build([user, widget])
    res = resolve_call("Widget", user, idx)
    assert res is not None and res.kind == "instantiate"


def test_builder_fills_edges_and_called_by():
    a = mk("a", file="m.py", symbol_path="m.a", calls=["b"])
    b = mk("b", file="m.py", symbol_path="m.b")
    data = build_call_graph([a, b])
    assert a.calls_out == ["m.b"]
    assert b.called_by == ["m.a"]
    assert len(data.edges) == 1
    assert data.metrics["m.b"].in_degree == 1
    assert data.metrics["m.a"].out_degree == 1


def test_has_test_via_test_edge():
    impl = mk("verify_token", file="auth.py", symbol_path="auth.verify_token")
    test = mk("test_verify_token", file="tests/test_auth.py",
              symbol_path="tests.test_auth.test_verify_token",
              ctype=ChunkType.TEST, calls=["verify_token"])
    build_call_graph([impl, test])
    assert impl.has_test is True


def test_untested_function_has_no_test():
    lonely = mk("untested_fn", file="m.py", symbol_path="m.untested_fn")
    build_call_graph([lonely])
    assert lonely.has_test is False


def test_centrality_normalized_to_hub():
    hub = mk("hub", file="m.py", symbol_path="m.hub")
    callers = [
        mk(f"c{i}", file="m.py", symbol_path=f"m.c{i}", calls=["hub"]) for i in range(4)
    ]
    data = build_call_graph([hub, *callers])
    # hub has the most edges → highest centrality (1.0 after normalization)
    assert data.metrics["m.hub"].centrality == 1.0
    assert data.metrics["m.hub"].in_degree == 4
