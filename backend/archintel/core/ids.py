"""Deterministic identity helpers (docs/04 §4.2, docs/12 §12.2).

These ids are stable functions of their inputs, so re-indexing the same code yields
the same ids — the basis for idempotent upserts (docs/26 §6).
"""

from __future__ import annotations

import hashlib
import re

_GITHUB_URL_RE = re.compile(
    r"github\.com[/:]+(?P<owner>[^/]+)/(?P<name>[^/.]+)(?:\.git)?/?$"
)


def _sha(text: str, length: int) -> str:
    """Return the first `length` hex chars of the sha256 of `text`."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def parse_repo_url(repo_url: str) -> tuple[str, str]:
    """Parse a GitHub URL into (owner, name).

    Accepts https and ssh-ish forms and an optional trailing `.git`/slash. For a local
    filesystem path, the parent dir name is used as owner and the dir name as name.
    """
    match = _GITHUB_URL_RE.search(repo_url.strip())
    if match:
        return match.group("owner"), match.group("name")
    # Fallback: treat as a local path → (parent_dir_name, dir_name).
    cleaned = repo_url.rstrip("/")
    parts = cleaned.split("/")
    name = parts[-1].removesuffix(".git") if parts else "repo"
    owner = parts[-2] if len(parts) >= 2 else "local"
    return owner or "local", name or "repo"


def make_repo_id(owner: str, name: str, embedding_model: str) -> str:
    """Compute the stable repo_id = hash(owner/name@embedding_model).

    The embedding model is part of the identity because a collection pins one embedder
    (docs/02 §2.6) — changing the embedder yields a new repo_id / collection.
    """
    return _sha(f"{owner}/{name}@{embedding_model}", 8)


def content_hash(code: str) -> str:
    """Compute the content hash of a chunk's source text."""
    return _sha(code, 16)


def make_chunk_id(repo_id: str, path: str, symbol_path: str, chash: str) -> str:
    """Compute the stable chunk_id = hash(repo_id + path + symbol_path + content_hash)."""
    return _sha(f"{repo_id}:{path}:{symbol_path}:{chash}", 16)


def collection_name(repo_id: str) -> str:
    """ChromaDB collection name for a repo (docs/02 §2.6)."""
    return f"repo_{repo_id}"
