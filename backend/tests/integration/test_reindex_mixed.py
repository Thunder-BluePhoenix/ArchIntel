"""Phase 1 integration: mixed py+ts repo ingest + content-hash re-index diffing."""

from __future__ import annotations

from pathlib import Path

import pytest

from archintel.core.chunking.treesitter_chunker import TreeSitterChunker
from archintel.core.engine import ArchIntelEngine
from archintel.core.models.chunk import Language

_TS_AVAILABLE = TreeSitterChunker().available


@pytest.fixture
def mixed_repo(tmp_path: Path) -> Path:
    root = tmp_path / "mixed"
    (root / "app").mkdir(parents=True)
    (root / "app" / "auth.py").write_text(
        "def verify_token(token: str) -> dict:\n"
        "    '''Verify an auth token and return the user.'''\n"
        "    return {'id': 1}\n",
        encoding="utf-8",
    )
    (root / "app" / "client.ts").write_text(
        "export async function fetchUser(id: number) {\n"
        "  return fetch(`/users/${id}`);\n"
        "}\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Mixed\n\n## Auth\n\nTokens are verified in auth.py.\n",
                                    encoding="utf-8")
    return root


def test_ast_chunks_have_symbol_paths(engine: ArchIntelEngine, mixed_repo: Path):
    record = engine.index(str(mixed_repo))
    # query the auth concept; with AST chunking + composed embeddings the function chunk wins
    from archintel.core.models.chat import ChatRequest

    resp = engine.chat(ChatRequest(repo_id=record.repo_id,
                                   message="verify auth token user", top_k=5))
    syms = {c.symbol_path for c in resp.citations}
    assert any("verify_token" in s for s in syms), syms


@pytest.mark.skipif(not _TS_AVAILABLE, reason="tree-sitter unavailable")
def test_typescript_is_chunked(engine: ArchIntelEngine, mixed_repo: Path):
    record = engine.index(str(mixed_repo))
    assert "typescript" in record.languages
    assert record.languages["typescript"] >= 1


def test_markdown_indexed_as_doc(engine: ArchIntelEngine, mixed_repo: Path):
    record = engine.index(str(mixed_repo))
    assert record.languages.get(Language.MARKDOWN.value, 0) >= 1


def test_reindex_unchanged_is_noop_then_change_reembeds(engine: ArchIntelEngine, mixed_repo: Path):
    first = engine.index(str(mixed_repo))
    count_before = engine.chroma.count(first.repo_id)

    # re-index with no changes (force) → same chunk set, same count
    engine.index(str(mixed_repo), force_reindex=True)
    assert engine.chroma.count(first.repo_id) == count_before

    # modify a file → its old chunk id is removed, the new one added (count stable here:
    # one function body changed → one chunk replaced)
    (mixed_repo / "app" / "auth.py").write_text(
        "def verify_token(token: str) -> dict:\n"
        "    '''Verify an auth token and return the user record.'''\n"
        "    return {'id': 2, 'token': token}\n",
        encoding="utf-8",
    )
    engine.index(str(mixed_repo), force_reindex=True)
    # the changed function should now be retrievable with its new body
    from archintel.core.models.chat import ChatRequest

    resp = engine.chat(ChatRequest(repo_id=first.repo_id, message="verify token user record"))
    assert resp.citations
