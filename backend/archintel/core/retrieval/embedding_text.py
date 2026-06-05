"""Embedding-text composition (docs/06 §6.3).

We embed a *composed* representation — not raw code alone — so retrieval matches on intent
and identity (symbol path, signature, docstring), not just code tokens. This materially
improves recall for natural-language queries even with a lexical embedder, and is the same
text used for both indexing and (mirrored) querying.
"""

from __future__ import annotations

from archintel.core.models.chunk import Chunk

_MAX_CODE_CHARS = 4000  # head+tail budget for very large chunk bodies


def build_embedding_text(chunk: Chunk) -> str:
    """Compose the text embedded for a chunk (docs/06 §6.3).

    Layout:
        [type] [language] symbol_path
        signature
        docstring (if any)
        ---
        code (head+tail truncated if oversized)
    """
    header = f"[{chunk.type.value}] [{chunk.language.value}] {chunk.symbol_path}"
    parts: list[str] = [header]
    if chunk.signature:
        parts.append(chunk.signature)
    if chunk.docstring:
        parts.append(chunk.docstring)
    parts.append("---")
    parts.append(_truncate(chunk.code))
    return "\n".join(parts)


def _truncate(code: str) -> str:
    """Keep head + tail of an oversized body (declarations + return), not a middle slice."""
    if len(code) <= _MAX_CODE_CHARS:
        return code
    half = _MAX_CODE_CHARS // 2
    return code[:half] + "\n… [truncated] …\n" + code[-half:]
