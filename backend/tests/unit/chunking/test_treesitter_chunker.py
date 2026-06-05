"""Unit tests for the tree-sitter JS/TS chunker (docs/06 §6.2.2).

Skipped automatically if the tree-sitter grammars are not loadable in the environment.
"""

from __future__ import annotations

import pytest

from archintel.core.chunking.treesitter_chunker import TreeSitterChunker
from archintel.core.models.chunk import ChunkType

CH = TreeSitterChunker()
pytestmark = pytest.mark.skipif(not CH.available, reason="tree-sitter grammars unavailable")


def _by_name(chunks, name):
    return next(c for c in chunks if c.name == name)


def test_empty_file_returns_no_chunks():
    assert CH.chunk("r", "a.ts", "  \n", "m") == []


def test_function_declaration():
    src = "export function add(a: number, b: number): number {\n  return a + b;\n}\n"
    chunks = CH.chunk("r", "math.ts", src, "m")
    fn = _by_name(chunks, "add")
    assert fn.type is ChunkType.FUNCTION
    assert fn.symbol_path == "math.add"
    assert fn.is_exported is True
    assert "a: number" in (fn.signature or "")


def test_class_with_method_and_calls():
    src = (
        "export class Service {\n"
        "  run() {\n"
        "    return helper();\n"
        "  }\n"
        "}\n"
    )
    chunks = CH.chunk("r", "svc.ts", src, "m")
    cls = _by_name(chunks, "Service")
    assert cls.type is ChunkType.CLASS
    assert cls.is_exported is True
    run = _by_name(chunks, "run")
    assert run.type is ChunkType.METHOD
    assert run.symbol_path == "svc.Service.run"
    assert "helper" in run.raw_call_sites


def test_arrow_function_binding():
    src = "export const handler = (req) => { return fetch(req.url); };\n"
    chunks = CH.chunk("r", "h.ts", src, "m")
    fn = _by_name(chunks, "handler")
    assert fn.type is ChunkType.FUNCTION
    assert fn.is_exported is True
    assert any("fetch" in c for c in fn.raw_call_sites)
    assert any("fetch" in c for c in fn.external_calls)  # I/O hint


def test_jsdoc_docstring_extracted():
    src = (
        "/**\n"
        " * Adds two numbers.\n"
        " */\n"
        "function add(a, b) { return a + b; }\n"
    )
    chunks = CH.chunk("r", "m.js", src, "m")
    fn = _by_name(chunks, "add")
    assert fn.docstring is not None and "Adds two numbers" in fn.docstring


def test_interface_declaration_ts():
    src = "export interface User {\n  id: number;\n  name: string;\n}\n"
    chunks = CH.chunk("r", "types.ts", src, "m")
    iface = _by_name(chunks, "User")
    assert iface.type is ChunkType.CLASS
    assert iface.is_exported is True


def test_tsx_file_parses():
    src = "export const App = () => { return null; };\n"
    chunks = CH.chunk("r", "App.tsx", src, "m")
    assert _by_name(chunks, "App").type is ChunkType.FUNCTION


def test_test_file_detection():
    src = "describe('x', () => {});\nfunction helper(){ return 1; }\n"
    chunks = CH.chunk("r", "x.test.ts", src, "m")
    assert _by_name(chunks, "helper").type is ChunkType.TEST
