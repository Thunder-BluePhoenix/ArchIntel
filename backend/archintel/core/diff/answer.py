"""Diff-aware answer assembly (docs/16 §16.6): build a change-grounded prompt + cite.

Combines the overlay's change summary, blast radius, and gap delta with normal code
retrieval, then asks the LLM. Citations carry `change_status` so the UI can flag touched code.
"""

from __future__ import annotations

from archintel.core.cost.meter import CostMeter
from archintel.core.diff.blast import BlastRadius
from archintel.core.diff.overlay import Overlay
from archintel.core.models.diff import ChangeStatus, DiffChatRequest, DiffCitation, GapDelta
from archintel.core.providers.base import LLMProvider
from archintel.core.retrieval.retriever import Retriever

_SYSTEM = (
    "You are reviewing a code change. Ground every claim in the CHANGE SUMMARY and CODE "
    "CONTEXT provided. Explain what the change does, its blast radius (who is affected), and "
    "any gaps it introduces or resolves. Cite code as [chunk:<id>]. If the context is "
    "insufficient, say so rather than guessing."
)


def _symbols(overlay: Overlay, status: ChangeStatus) -> list[str]:
    return [c.symbol_path for c in overlay.changes if c.status is status]


def build_diff_citations(overlay: Overlay, retrieved: list) -> list[DiffCitation]:
    """Changed chunks (with status) + retrieved context (unchanged), deduped by chunk_id."""
    out: list[DiffCitation] = []
    seen: set[str] = set()
    for ch in overlay.changes:
        after = ch.after
        cid = after.chunk_id if after else (ch.base_chunk_id or ch.symbol_path)
        if cid in seen:
            continue
        seen.add(cid)
        out.append(DiffCitation(
            chunk_id=cid, file=ch.file,
            start_line=after.start_line if after else 0,
            end_line=after.end_line if after else 0,
            symbol_path=ch.symbol_path, score=1.0, via="gap", change_status=ch.status,
        ))
    for c in retrieved:
        if c.chunk_id in seen:
            continue
        seen.add(c.chunk_id)
        out.append(DiffCitation(**c.model_dump(), change_status=ChangeStatus.UNCHANGED))
    return out


def answer_diff(
    llm: LLMProvider,
    retriever: Retriever,
    meter: CostMeter | None,
    repo_id: str,
    req: DiffChatRequest,
    overlay: Overlay,
    blast: BlastRadius,
    gap_delta: GapDelta,
) -> tuple[str, list[DiffCitation], str, str, float]:
    ctx = retriever.retrieve(repo_id, req.message, req.top_k)

    def _list(xs: list[str]) -> str:
        return ", ".join(xs) if xs else "(none)"

    summary = (
        f"Files changed: {overlay.stats.files_changed} "
        f"(+{overlay.stats.additions}/-{overlay.stats.deletions})\n"
        f"Added: {_list(_symbols(overlay, ChangeStatus.ADDED))}\n"
        f"Changed: {_list(_symbols(overlay, ChangeStatus.CHANGED))}\n"
        f"Deleted: {_list(_symbols(overlay, ChangeStatus.DELETED))}\n"
        f"Blast radius: {blast.summary}\n"
        f"Gaps introduced: {_list([g.title for g in gap_delta.introduced])}\n"
        f"Gaps resolved: {_list([g.title for g in gap_delta.resolved])}"
    )
    prompt = (
        f"## CHANGE SUMMARY\n{summary}\n\n"
        f"## CODE CONTEXT\n{ctx.chunks_block}\n\n"
        f"## QUESTION\n{req.message}"
    )
    completion = llm.complete(
        [{"role": "user", "content": prompt}], system=_SYSTEM, max_tokens=1024
    )
    cost = (
        meter.record_llm(completion, repo_id=repo_id, operation="diff_chat")
        if meter is not None else 0.0
    )
    citations = build_diff_citations(overlay, ctx.citations)
    return completion.text, citations, completion.provider, completion.model, cost
