"""Unit tests for the Python AST chunker (docs/24 §2 step 5 minimum cases)."""

from __future__ import annotations

from archintel.core.chunking.python_chunker import PythonChunker
from archintel.core.models.chunk import ChunkType

CH = PythonChunker()


def _by_name(chunks, name):
    return next(c for c in chunks if c.name == name)


def test_empty_file_returns_no_chunks():
    assert CH.chunk("r", "a.py", "   \n\n", "m") == []


def test_malformed_source_returns_no_chunks():
    assert CH.chunk("r", "a.py", "def (:\n  pass", "m") == []  # syntax error → skip


def test_single_function_metadata():
    src = (
        "import os\n\n"
        "def greet(name: str) -> str:\n"
        "    '''Return a greeting.'''\n"
        "    return f'hi {name}'\n"
    )
    chunks = CH.chunk("r", "pkg/util.py", src, "m")
    fn = _by_name(chunks, "greet")
    assert fn.type is ChunkType.FUNCTION
    assert fn.symbol_path == "pkg.util.greet"
    assert fn.docstring == "Return a greeting."
    assert fn.signature == "def greet(name: str) -> str"
    assert fn.is_exported is True
    assert "import os" in fn.imports[0]
    assert fn.start_line == 3


def test_class_with_methods():
    src = (
        "class Service:\n"
        "    '''A service.'''\n"
        "    def __init__(self):\n"
        "        self.x = 1\n"
        "    def run(self):\n"
        "        return helper()\n"
    )
    chunks = CH.chunk("r", "svc.py", src, "m")
    cls = _by_name(chunks, "Service")
    assert cls.type is ChunkType.CLASS
    assert cls.docstring == "A service."
    run = _by_name(chunks, "run")
    assert run.type is ChunkType.METHOD
    assert run.symbol_path == "svc.Service.run"
    assert run.parent_symbol == "svc.Service"
    assert "helper" in run.raw_call_sites  # call-site extraction


def test_nested_function_symbol_path():
    src = "def outer():\n    def inner():\n        return 1\n    return inner\n"
    chunks = CH.chunk("r", "m.py", src, "m")
    # outer is a top-level function; inner is nested (captured within outer's body).
    outer = _by_name(chunks, "outer")
    assert outer.symbol_path == "m.outer"
    assert "def inner" in outer.code


def test_underscore_not_exported_and_dunder_all_overrides():
    src = "__all__ = ['pub']\n\ndef pub():\n    pass\n\ndef _priv():\n    pass\n"
    chunks = CH.chunk("r", "m.py", src, "m")
    assert _by_name(chunks, "pub").is_exported is True
    assert _by_name(chunks, "_priv").is_exported is False


def test_test_file_detection():
    src = "def test_login():\n    assert True\n"
    chunks = CH.chunk("r", "tests/test_login.py", src, "m")
    assert _by_name(chunks, "test_login").type is ChunkType.TEST


def test_entrypoint_via_route_decorator():
    src = (
        "import app\n\n"
        "@app.post('/charge')\n"
        "def charge():\n"
        "    return 1\n"
    )
    chunks = CH.chunk("r", "api.py", src, "m")
    charge = _by_name(chunks, "charge")
    assert charge.is_entrypoint is True
    assert charge.decorators == ["@app.post('/charge')"]


def test_module_chunk_captures_top_level():
    src = "import os\nCONST = 3\n\ndef f():\n    pass\n"
    chunks = CH.chunk("r", "m.py", src, "m")
    module = _by_name(chunks, "m")
    assert module.type is ChunkType.MODULE
    assert "CONST = 3" in module.code


def test_oversize_function_is_truncated():
    body = "\n".join(f"    x{i} = {i}" for i in range(500))
    src = f"def big():\n{body}\n"
    big = _by_name(CH.chunk("r", "m.py", src, "m"), "big")
    assert "[truncated]" in big.code
    assert big.end_line >= 500
