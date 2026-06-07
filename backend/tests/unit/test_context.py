"""Unit tests for context assembly + token budgeting (docs/09 §9.2.1)."""

from __future__ import annotations

from archintel.core.retrieval.context import ContextAssembler, estimate_tokens


def _hit(cid: str, code: str, score: float = 0.5) -> dict:
    return {
        "id": cid,
        "document": code,
        "score": score,
        "metadata": {
            "path": f"app/{cid}.py",
            "symbol_path": f"app.{cid}",
            "start_line": 1,
            "end_line": 5,
            "type": "function",
            "language": "python",
        },
    }


def test_all_included_under_budget():
    hits = [_hit("a", "def a(): pass"), _hit("b", "def b(): pass")]
    out = ContextAssembler(token_budget=10_000).assemble(hits)
    assert out.included == 2
    assert out.truncated is False
    assert len(out.citations) == 2
    assert "[chunk:a]" in out.chunks_block and "[chunk:b]" in out.chunks_block
    assert "```python" in out.chunks_block


def test_truncates_when_budget_exceeded():
    big = "x = 1\n" * 500
    hits = [_hit("a", big), _hit("b", big), _hit("c", big)]
    out = ContextAssembler(token_budget=200).assemble(hits)
    assert out.truncated is True
    assert out.included < 3


def test_always_includes_top_hit_even_if_over_budget():
    huge = "y = 2\n" * 1000
    out = ContextAssembler(token_budget=1).assemble([_hit("a", huge)])
    assert out.included == 1  # top hit always kept
    assert out.truncated is False  # nothing was dropped


def test_empty_hits():
    out = ContextAssembler().assemble([])
    assert out.included == 0
    assert out.chunks_block == ""
    assert out.truncated is False


def test_citation_order_preserved():
    hits = [_hit("first", "a", 0.9), _hit("second", "b", 0.8), _hit("third", "c", 0.7)]
    out = ContextAssembler(token_budget=10_000).assemble(hits)
    assert [c.chunk_id for c in out.citations] == ["first", "second", "third"]


def test_estimate_tokens():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2  # ceil(5/4)
