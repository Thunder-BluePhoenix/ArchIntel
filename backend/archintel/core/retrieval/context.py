"""Context assembly + token budgeting (docs/09 §9.2.1, docs/25 §4.1).

Renders ranked vector hits into the CHAT_PROMPT code-context block + Citation list, with
**code-first fill**: chunks are packed in rank order until a token budget is reached, then
the rest are dropped and `truncated` is set. Phase 2 has only a code budget; Phase 3 adds
a separate gap budget (the 80/15/5 split in doc 09 §9.2.1) on top of this.

Token counting is a cheap char/4 heuristic (no tokenizer dependency); it is intentionally
conservative so we never overflow a provider's real context window.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from archintel.core.models.chat import Citation

# Default code-context budget in *estimated* tokens. Sized well under the smallest
# provider window we target; the orchestrator can override per provider in Phase 7.
DEFAULT_CONTEXT_TOKEN_BUDGET = 12_000
CHARS_PER_TOKEN = 4

_FENCE = {
    "python": "python",
    "javascript": "javascript",
    "typescript": "typescript",
    "tsx": "tsx",
    "jsx": "jsx",
    "markdown": "markdown",
}


@dataclass
class AssembledContext:
    """Result of assembling retrieved hits into a prompt block."""

    chunks_block: str = ""
    citations: list[Citation] = field(default_factory=list)
    included: int = 0
    truncated: bool = False


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (char/4 heuristic)."""
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def decode_list_meta(meta: dict, key: str) -> list:
    """Decode a JSON-encoded list metadata field (docs/04 §4.8)."""
    raw = meta.get(key)
    if not raw:
        return []
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return []


def _fence_language(language: str) -> str:
    return _FENCE.get(language, "")


def render_block(hit: dict) -> tuple[str, Citation]:
    """Render one hit into a (prompt_block, citation) pair (docs/25 §4.1)."""
    meta = hit.get("metadata", {}) or {}
    cid = hit["id"]
    path = meta.get("path", "")
    symbol_path = meta.get("symbol_path", path)
    start = int(meta.get("start_line", 0) or 0)
    end = int(meta.get("end_line", 0) or 0)
    ctype = meta.get("type", "module")
    language = meta.get("language", "")
    score = float(hit.get("score", 0.0))
    via = hit.get("via", "vector")
    header = f"[chunk:{cid}] {symbol_path}  ·  {ctype}  ·  {path}:{start}-{end}  ·  via={via}"
    block = f"{header}\n```{_fence_language(language)}\n{hit.get('document', '')}\n```"
    citation = Citation(
        chunk_id=cid,
        file=path,
        start_line=start,
        end_line=end,
        symbol_path=symbol_path,
        score=round(score, 4),
        via=via if via in ("vector", "graph", "gap") else "vector",
    )
    return block, citation


class ContextAssembler:
    """Pack ranked hits into a budgeted prompt block (code-first fill)."""

    def __init__(self, token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET) -> None:
        self.token_budget = token_budget

    def assemble(self, hits: list[dict]) -> AssembledContext:
        """Render hits in rank order until the token budget is hit; mark truncation."""
        blocks: list[str] = []
        citations: list[Citation] = []
        used = 0
        truncated = False
        for hit in hits:
            block, citation = render_block(hit)
            cost = estimate_tokens(block)
            # Always include at least the top hit, even if it alone exceeds the budget.
            if blocks and used + cost > self.token_budget:
                truncated = True
                break
            blocks.append(block)
            citations.append(citation)
            used += cost
        return AssembledContext(
            chunks_block="\n\n".join(blocks),
            citations=citations,
            included=len(blocks),
            truncated=truncated,
        )
