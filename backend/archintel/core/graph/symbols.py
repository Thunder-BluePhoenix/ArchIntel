"""Symbol index for call resolution (docs/06 §6.4 Phase A).

Indexes all defined chunks by short name and by full symbol_path so the resolver can map a
call expression to the chunk it most likely targets. "Same module" is approximated by
"same file", which the AST chunkers guarantee shares a symbol_path prefix.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from archintel.core.models.chunk import Chunk, ChunkType

# Chunk types that can be the *target* of a call/instantiation (modules can't be called).
_TARGETABLE = {ChunkType.FUNCTION, ChunkType.METHOD, ChunkType.CLASS, ChunkType.TEST}


def short_name(symbol_or_call: str) -> str:
    """Return the last dotted segment (e.g. `self.run`→`run`, `pkg.mod.f`→`f`)."""
    return symbol_or_call.split(".")[-1]


@dataclass
class SymbolIndex:
    """Lookup tables over a repo's chunks."""

    by_short: dict[str, list[Chunk]] = field(default_factory=lambda: defaultdict(list))
    by_path: dict[str, Chunk] = field(default_factory=dict)

    @classmethod
    def build(cls, chunks: list[Chunk]) -> SymbolIndex:
        """Build the index from all chunks (only call-targetable ones are indexed by name)."""
        idx = cls()
        for chunk in chunks:
            idx.by_path[chunk.symbol_path] = chunk
            if chunk.type in _TARGETABLE:
                idx.by_short[short_name(chunk.symbol_path)].append(chunk)
        return idx

    def candidates(self, call_name: str) -> list[Chunk]:
        """Return chunks whose short name matches the call's short name."""
        return self.by_short.get(short_name(call_name), [])
