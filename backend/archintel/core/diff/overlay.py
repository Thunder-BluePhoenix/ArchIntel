"""Ephemeral diff overlay (docs/16 §16.3): map hunks to chunks + classify changes.

Nothing here is persisted. CHANGED/DELETED are found by overlapping the diff's old-side
removed lines with the indexed (base) chunk ranges; ADDED + after-content come from
re-chunking the head version of each changed file.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archintel.core.chunking.registry import default_chunkers, pick_chunker
from archintel.core.diff.parser import FileDiff
from archintel.core.models.chunk import Chunk
from archintel.core.models.diff import ChangeStatus, DiffStats


@dataclass
class ChunkChange:
    status: ChangeStatus
    symbol_path: str
    name: str
    file: str
    base_chunk_id: str | None = None          # indexed chunk (CHANGED/DELETED)
    after: Chunk | None = None                # re-chunked head version (ADDED/CHANGED)


@dataclass
class Overlay:
    changes: list[ChunkChange] = field(default_factory=list)
    stats: DiffStats = field(default_factory=DiffStats)

    @property
    def affected_base_ids(self) -> list[str]:
        return [c.base_chunk_id for c in self.changes
                if c.base_chunk_id and c.status in (ChangeStatus.CHANGED, ChangeStatus.DELETED)]

    @property
    def after_chunks(self) -> list[Chunk]:
        return [c.after for c in self.changes if c.after is not None]


def _overlaps(start: int, end: int, lines: set[int]) -> bool:
    return any(start <= ln <= end for ln in lines)


def chunk_source(repo_id: str, path: str, source: str) -> list[Chunk]:
    """Re-chunk one file's content (overlay only — embedding_model irrelevant)."""
    if not source:
        return []
    chunker = pick_chunker(default_chunkers(), path)
    if chunker is None:
        return []
    return chunker.chunk(repo_id, path, source, embedding_model="overlay")


def build_overlay(
    repo_id: str,
    file_diffs: list[FileDiff],
    base_nodes: list[dict],
    head_files: dict[str, str],
) -> Overlay:
    """Build the change set. `base_nodes` are graph node dicts; `head_files` maps changed
    file paths → head content (empty/absent ⇒ re-chunk skipped, e.g. PR/raw-diff mode)."""
    base_by_file: dict[str, list[dict]] = {}
    for n in base_nodes:
        base_by_file.setdefault(n["file"], []).append(n)

    changes: list[ChunkChange] = []
    stats = DiffStats(files_changed=len(file_diffs))
    for fd in file_diffs:
        stats.additions += fd.additions
        stats.deletions += fd.deletions
        base_chunks = base_by_file.get(fd.path, [])
        base_symbols = {n["symbol_path"] for n in base_chunks}
        affected = [
            n for n in base_chunks
            if _overlaps(n["start_line"], n["end_line"], fd.removed_lines)
            or _inserted_into(n["start_line"], n["end_line"], fd.insertions)
        ]

        head_chunks = chunk_source(repo_id, fd.path, head_files.get(fd.path, ""))
        head_by_symbol = {c.symbol_path: c for c in head_chunks}

        # ADDED: head symbols not in base that overlap added lines
        for c in head_chunks:
            is_added = c.symbol_path not in base_symbols
            if is_added and _overlaps(c.start_line, c.end_line, fd.added_lines):
                changes.append(ChunkChange(
                    status=ChangeStatus.ADDED, symbol_path=c.symbol_path, name=c.name,
                    file=fd.path, after=c,
                ))
        # CHANGED / DELETED from the affected base chunks
        for n in affected:
            after = head_by_symbol.get(n["symbol_path"])
            if after is not None:
                changes.append(ChunkChange(
                    status=ChangeStatus.CHANGED, symbol_path=n["symbol_path"], name=n["name"],
                    file=fd.path, base_chunk_id=n["chunk_id"], after=after,
                ))
            else:
                changes.append(ChunkChange(
                    status=ChangeStatus.DELETED, symbol_path=n["symbol_path"], name=n["name"],
                    file=fd.path, base_chunk_id=n["chunk_id"],
                ))
    return Overlay(changes=changes, stats=stats)


def _inserted_into(start: int, end: int, insertions: list[tuple[int, bool]]) -> bool:
    """True if an added line lands inside the base symbol [start, end]: strictly between two
    of its lines, or right after its last line while indented (still part of the body)."""
    for after, indented in insertions:
        if start <= after < end or (after == end and indented):
            return True
    return False
