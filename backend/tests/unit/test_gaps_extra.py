"""Unit tests for the additional detectors: contract_drift, test_code_drift, stale_test."""

from __future__ import annotations

from archintel.core.gaps.base import GapContext
from archintel.core.gaps.consistency import ContractDriftDetector, TestCodeDriftDetector
from archintel.core.gaps.staleness import STALE_SECONDS, StaleTestDetector
from archintel.core.models.chunk import Chunk, ChunkType, Language


def chunk(
    *, symbol_path, ctype, name=None, file="m.py", parent=None, signature="()",
    base_classes=None, imports=None, calls_out=None, ts=None,
) -> Chunk:
    return Chunk(
        chunk_id=symbol_path, repo_id="r", type=ctype, name=name or symbol_path.split(".")[-1],
        file=file, language=Language.PYTHON, code="...", symbol_path=symbol_path,
        start_line=1, end_line=3, content_hash="h" + symbol_path, signature=signature,
        parent_symbol=parent, base_classes=base_classes or [], imports=imports or [],
        calls_out=calls_out or [], last_modified_ts=ts,
    )


def _ctx(chunks):
    return GapContext.build("r", chunks)


# ── contract_drift ──
def test_contract_drift_flags_divergent_override():
    base = chunk(symbol_path="m.Base", ctype=ChunkType.CLASS)
    sub = chunk(symbol_path="m.Sub", ctype=ChunkType.CLASS, base_classes=["Base"])
    base_m = chunk(symbol_path="m.Base.run", ctype=ChunkType.METHOD, name="run",
                   parent="m.Base", signature="def run(self, a, b)")
    sub_m = chunk(symbol_path="m.Sub.run", ctype=ChunkType.METHOD, name="run",
                  parent="m.Sub", signature="def run(self, a)")  # dropped `b`
    gaps = ContractDriftDetector().detect(_ctx([base, sub, base_m, sub_m]))
    assert gaps and gaps[0].type.value == "contract_drift"
    assert gaps[0].primary_chunk_id == "m.Sub.run"


def test_contract_drift_clean_when_signatures_match():
    base = chunk(symbol_path="m.Base", ctype=ChunkType.CLASS)
    sub = chunk(symbol_path="m.Sub", ctype=ChunkType.CLASS, base_classes=["Base"])
    base_m = chunk(symbol_path="m.Base.run", ctype=ChunkType.METHOD, name="run",
                   parent="m.Base", signature="def run(self, a)")
    sub_m = chunk(symbol_path="m.Sub.run", ctype=ChunkType.METHOD, name="run",
                  parent="m.Sub", signature="def run(self, a)")
    assert ContractDriftDetector().detect(_ctx([base, sub, base_m, sub_m])) == []


def test_contract_drift_skips_external_base():
    sub = chunk(symbol_path="m.Sub", ctype=ChunkType.CLASS, base_classes=["dict"])  # stdlib base
    sub_m = chunk(symbol_path="m.Sub.run", ctype=ChunkType.METHOD, name="run",
                  parent="m.Sub", signature="def run(self)")
    assert ContractDriftDetector().detect(_ctx([sub, sub_m])) == []


# ── test_code_drift ──
def test_test_code_drift_flags_missing_import():
    mod = chunk(symbol_path="app.auth", ctype=ChunkType.MODULE, file="app/auth.py")
    # verify_token does NOT exist as a defined symbol → drift
    t = chunk(symbol_path="tests.test_auth.test_it", ctype=ChunkType.TEST, name="test_it",
              file="tests/test_auth.py", imports=["from app.auth import verify_token"])
    gaps = TestCodeDriftDetector().detect(_ctx([mod, t]))
    assert gaps and gaps[0].type.value == "test_code_drift"
    assert "verify_token" in gaps[0].title


def test_test_code_drift_clean_when_symbol_exists():
    mod = chunk(symbol_path="app.auth", ctype=ChunkType.MODULE, file="app/auth.py")
    fn = chunk(symbol_path="app.auth.verify_token", ctype=ChunkType.FUNCTION, name="verify_token")
    t = chunk(symbol_path="tests.test_auth.test_it", ctype=ChunkType.TEST, name="test_it",
              file="tests/test_auth.py", imports=["from app.auth import verify_token"])
    assert TestCodeDriftDetector().detect(_ctx([mod, fn, t])) == []


def test_test_code_drift_ignores_stdlib_imports():
    t = chunk(symbol_path="tests.t.test_it", ctype=ChunkType.TEST, name="test_it",
              file="tests/t.py", imports=["from os import path", "import pytest"])
    assert TestCodeDriftDetector().detect(_ctx([t])) == []


# ── stale_test ──
def test_stale_test_flags_old_test_for_new_code():
    code = chunk(symbol_path="m.impl", ctype=ChunkType.FUNCTION, name="impl",
                 ts=10_000_000 + 2 * STALE_SECONDS)
    test = chunk(symbol_path="m.test_impl", ctype=ChunkType.TEST, name="test_impl",
                 calls_out=["m.impl"], ts=10_000_000)
    gaps = StaleTestDetector().detect(_ctx([code, test]))
    assert gaps and gaps[0].type.value == "stale_test"
    assert gaps[0].recency_factor > 0


def test_stale_test_clean_when_recent():
    code = chunk(symbol_path="m.impl", ctype=ChunkType.FUNCTION, name="impl", ts=10_000_000)
    test = chunk(symbol_path="m.test_impl", ctype=ChunkType.TEST, name="test_impl",
                 calls_out=["m.impl"], ts=10_000_000)
    assert StaleTestDetector().detect(_ctx([code, test])) == []
