"""Integration test for GET /chunks/{repo_id}/{chunk_id} (docs/05 §5.7)."""

from __future__ import annotations

import pytest

from archintel.core.engine import ArchIntelEngine, ChunkNotFoundError


def test_get_chunk_returns_code_and_location(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    # find a real chunk id from the repo's collection
    ids = list(engine.chroma.existing_ids(rec.repo_id))
    assert ids, "expected indexed chunks"
    view = engine.get_chunk(rec.repo_id, ids[0])
    assert view.chunk_id == ids[0]
    assert view.repo_id == rec.repo_id
    assert view.code  # has source text
    assert view.file


def test_get_unknown_chunk_raises(engine: ArchIntelEngine, sample_repo):
    rec = engine.index(str(sample_repo))
    with pytest.raises(ChunkNotFoundError):
        engine.get_chunk(rec.repo_id, "does-not-exist")
