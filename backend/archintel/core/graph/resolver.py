"""Call resolution (docs/06 §6.4 Phase C).

Best-effort, confidence-tagged resolution of a call expression to the chunk it targets.
Precision over recall: ambiguous calls (multiple same-name candidates with no
disambiguation) are dropped rather than guessed, to avoid false graph edges. Confidence
lets traversal/visualization distinguish certain vs probable edges.
"""

from __future__ import annotations

from dataclasses import dataclass

from archintel.core.graph.symbols import SymbolIndex
from archintel.core.models.chunk import Chunk, ChunkType

# Confidence tiers.
C_RECURSION = 0.95   # a function calling itself
C_SAME_FILE = 0.85   # callee defined in the same file (≈ same module/scope)
C_UNIQUE = 0.70      # exactly one repo-wide definition of that name
C_IMPORTED = 0.60    # multiple defs, one whose module appears in the caller's imports


@dataclass
class Resolution:
    target_id: str
    confidence: float
    kind: str  # "call" | "instantiate"


def _module_of(symbol_path: str) -> str:
    """Module prefix of a symbol_path (drop the final segment)."""
    return symbol_path.rsplit(".", 1)[0] if "." in symbol_path else symbol_path


def _kind_for(target: Chunk) -> str:
    return "instantiate" if target.type is ChunkType.CLASS else "call"


def resolve_call(call_name: str, caller: Chunk, index: SymbolIndex) -> Resolution | None:
    """Resolve one call expression from `caller` to a target chunk, or None if unresolved.

    Resolution order (highest confidence first): recursion → same-file → unique repo-wide
    name → imported-module disambiguation. Ambiguous (>1 candidate, no disambiguation) → None.
    """
    candidates = index.candidates(call_name)
    if not candidates:
        return None

    # Recursion: the caller itself is a candidate.
    for c in candidates:
        if c.chunk_id == caller.chunk_id:
            return Resolution(c.chunk_id, C_RECURSION, _kind_for(c))

    # Same file (≈ same module/scope) — strongest non-recursive signal.
    same_file = [c for c in candidates if c.file == caller.file]
    if len(same_file) == 1:
        t = same_file[0]
        return Resolution(t.chunk_id, C_SAME_FILE, _kind_for(t))

    # Unique repo-wide definition.
    if len(candidates) == 1:
        t = candidates[0]
        return Resolution(t.chunk_id, C_UNIQUE, _kind_for(t))

    # Disambiguate by the caller's imports: prefer a candidate whose module is imported.
    imports_blob = " ".join(caller.imports)
    imported = [c for c in candidates if _module_of(c.symbol_path) in imports_blob]
    if len(imported) == 1:
        t = imported[0]
        return Resolution(t.chunk_id, C_IMPORTED, _kind_for(t))

    # Ambiguous → skip (precision over recall).
    return None
