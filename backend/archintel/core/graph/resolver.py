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


def _shape_filter(call_name: str, caller: Chunk, candidates: list[Chunk]) -> list[Chunk]:
    """Drop candidates the call's *shape* rules out (matching on the bare name alone links
    `context.update(...)` — a dict method — to an unrelated view function named `update`).

    - `f()` (no receiver) can't be a method: keep functions/classes.
    - `self.f()` / `cls.f()` / `super().f()`: methods only.
    - `obj.f()`: a method, or a module-level def only when `obj` is a name the caller
      imported (`helpers.f()`, `flask.render_template()`).
    """
    if caller.language.value != "python":
        return candidates  # JS/TS import & call shapes differ; keep name matching there
    if "." not in call_name:
        return [c for c in candidates if c.type is not ChunkType.METHOD]
    receiver = call_name.rsplit(".", 1)[0]
    methods = [c for c in candidates if c.type is ChunkType.METHOD]
    if receiver in ("self", "cls") or receiver.startswith("super("):
        return methods
    root = receiver.split(".")[0]
    imported_names: set[str] = set()
    for imp in caller.imports:  # "import a.b" binds `a`; "from x import y" binds `y`
        for tok in imp.replace(",", " ").split():
            imported_names.update((tok, tok.split(".")[0]))
    if root in imported_names:
        return candidates
    return methods


def resolve_call(call_name: str, caller: Chunk, index: SymbolIndex) -> Resolution | None:
    """Resolve one call expression from `caller` to a target chunk, or None if unresolved.

    Resolution order (highest confidence first): recursion → same-file → unique repo-wide
    name → imported-module disambiguation. Ambiguous (>1 candidate, no disambiguation) → None.
    """
    candidates = _shape_filter(call_name, caller, index.candidates(call_name))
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
