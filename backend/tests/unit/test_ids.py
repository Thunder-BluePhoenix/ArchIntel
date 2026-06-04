"""Unit tests for deterministic identity helpers (docs/04 §4.2)."""

from __future__ import annotations

from archintel.core.ids import (
    collection_name,
    content_hash,
    make_chunk_id,
    make_repo_id,
    parse_repo_url,
)


def test_parse_github_https_url():
    assert parse_repo_url("https://github.com/pallets/flask") == ("pallets", "flask")


def test_parse_github_url_with_dotgit_and_slash():
    assert parse_repo_url("https://github.com/pallets/flask.git/") == ("pallets", "flask")


def test_parse_local_path_fallback():
    owner, name = parse_repo_url("/tmp/work/my-repo")
    assert (owner, name) == ("work", "my-repo")


def test_repo_id_is_deterministic_and_embedder_scoped():
    a = make_repo_id("pallets", "flask", "hash-bow-512")
    b = make_repo_id("pallets", "flask", "hash-bow-512")
    c = make_repo_id("pallets", "flask", "voyage-code-3")
    assert a == b
    assert a != c  # embedder is part of identity (docs/02 §2.6)
    assert len(a) == 8


def test_chunk_id_changes_with_content():
    h1 = content_hash("def f(): pass")
    h2 = content_hash("def f(): return 1")
    assert h1 != h2
    cid1 = make_chunk_id("repo", "a.py", "a.f", h1)
    cid2 = make_chunk_id("repo", "a.py", "a.f", h2)
    assert cid1 != cid2  # delete+insert on body change (docs/12 §12.2.2)


def test_collection_name():
    assert collection_name("abc123") == "repo_abc123"
