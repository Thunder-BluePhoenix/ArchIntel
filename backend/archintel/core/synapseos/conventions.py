"""Convention inference for check_before_write (docs/22 §22.3.1).

Heuristics over the persisted graph nodes + the most-similar existing chunks: observed
naming style, how peers handle errors/logging/IO, name collisions, and a likely name for
the thing being described. Leads for a host's code-gen agent, not guarantees.
"""

from __future__ import annotations

import re

_STOP = {"a", "an", "the", "to", "for", "that", "function", "method", "class", "new", "add",
         "create", "build", "make", "which", "and", "or", "of", "in", "on", "with"}


def _is_snake(name: str) -> bool:
    core = name.lstrip("_")  # private/dunder names are still snake_case underneath
    return bool(re.fullmatch(r"[a-z][a-z0-9_]*", core))


def _is_camel(name: str) -> bool:
    return bool(re.fullmatch(r"[a-z]+([A-Z][a-z0-9]*)+", name))


def infer_naming(nodes: list[dict]) -> dict[str, str]:
    """Observed naming patterns across the repo's symbols."""
    funcs = [n["name"] for n in nodes if n.get("type") in ("function", "method") and n.get("name")]
    classes = [n["name"] for n in nodes if n.get("type") == "class" and n.get("name")]
    tests = [n["file"] for n in nodes if n.get("type") == "test" and n.get("file")]
    out: dict[str, str] = {}
    if funcs:
        snake = sum(_is_snake(f) for f in funcs)
        out["functions"] = "snake_case" if snake >= len(funcs) / 2 else "camelCase"
    if classes:
        out["classes"] = "PascalCase"
    if tests:
        out["test_files"] = "test_*.py" if any("test_" in t for t in tests) else "*_test.py"
    return out


def infer_calling(similar: list) -> dict[str, str]:
    """How the nearest existing code handles cross-cutting concerns (from imports/calls)."""
    parts: list[str] = []
    for c in similar:
        parts.extend(getattr(c, "imports", []))
        parts.extend(getattr(c, "calls_out", []))
        parts.append(getattr(c, "code", ""))
    blob = " ".join(parts).lower()
    out: dict[str, str] = {}
    if "structlog" in blob:
        out["logging"] = "structlog.get_logger(__name__)"
    elif "logging" in blob:
        out["logging"] = "stdlib logging"
    if "raise " in blob or "error" in blob:
        out["error_handling"] = "raises exceptions"
    if "try" in blob:
        out["error_handling"] = "try/except"
    if "async def" in blob or "await" in blob:
        out["concurrency"] = "async/await"
    return out


def name_conflicts(description: str, nodes: list[dict]) -> list[str]:
    """Existing symbols whose short name appears in the description (likely collision)."""
    existing = {n["name"]: n.get("symbol_path", n["name"]) for n in nodes if n.get("name")}
    tokens = {t for t in re.findall(r"[a-z_][a-z0-9_]+", description.lower()) if t not in _STOP}
    out: list[str] = []
    for tok in tokens:
        if tok in existing and len(tok) > 3:
            out.append(f"a symbol named `{tok}` already exists at `{existing[tok]}`")
    return out


def intended_name(description: str) -> str:
    """Best-guess snake_case identifier for the described thing."""
    words = [w for w in re.findall(r"[a-zA-Z]+", description.lower()) if w not in _STOP]
    return "_".join(words[:3]) if words else "new_symbol"
