"""Consistency detectors (docs/06 §6.5): two sources disagree.

docstring_drift (docstring ↔ signature) · doc_code_drift (docs ↔ code symbols).
test_code_drift / contract_drift are registered as a later refinement.
"""

from __future__ import annotations

import re

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

# Documented-parameter patterns across common docstring styles.
_DOC_PARAM_RES = [
    re.compile(r":param\s+(\w+)\s*:"),          # reST  :param name:
    re.compile(r"@param\s+(\w+)"),               # JSDoc @param name
    re.compile(r"^\s{2,}(\w+)\s*(?:\([^)]*\))?\s*:", re.MULTILINE),  # Google "  name: ..."
]
# Backticked code-like tokens in docs (snake_case, CamelCase, or dotted paths).
_DOC_REF_RE = re.compile(r"`([A-Za-z_][\w.]*[\w])`")
_CODELIKE_RE = re.compile(r"(_|[a-z][A-Z]|\.)")


def _signature_params(signature: str | None) -> set[str]:
    """Extract parameter names from a rendered signature string."""
    if not signature or "(" not in signature:
        return set()
    inner = signature[signature.index("(") + 1 : signature.rfind(")")] if ")" in signature else ""
    params: set[str] = set()
    for part in inner.split(","):
        token = part.strip()
        if not token or token in ("self", "cls", "*", "/"):
            continue
        token = token.lstrip("*")
        name = re.split(r"[:=\s]", token, maxsplit=1)[0].strip()
        if name and name.isidentifier():
            params.add(name)
    return params


class DocstringDriftDetector:
    name = "consistency.docstring_drift"
    family = GapFamily.CONSISTENCY
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in (ChunkType.FUNCTION, ChunkType.METHOD) or not c.docstring:
                continue
            documented: set[str] = set()
            for rx in _DOC_PARAM_RES:
                documented.update(rx.findall(c.docstring))
            documented.discard("self")
            documented.discard("cls")
            if not documented:
                continue
            actual = _signature_params(c.signature)
            phantom = documented - actual
            if phantom:
                names = ", ".join(sorted(phantom))
                out.append(RawGap(
                    type=GapType.DOCSTRING_DRIFT,
                    primary_chunk_id=c.chunk_id,
                    title=f"`{c.name}` docstring documents unknown param(s): {names}",
                    detail=(f"Docstring documents {names} but the signature "
                            f"{c.signature or '()'} has no such parameter(s) — likely renamed."),
                    suggestion="Update the docstring to match the current signature.",
                    confidence=0.6,
                    impact=ctx.impact(c),
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


class DocCodeDriftDetector:
    name = "consistency.doc_code_drift"
    family = GapFamily.CONSISTENCY
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.DOC:
                continue
            missing: list[str] = []
            for ref in _DOC_REF_RE.findall(c.code):
                short = ref.split(".")[-1]
                if not _CODELIKE_RE.search(ref) or len(short) <= 2:
                    continue  # skip prose words / trivial tokens
                if short not in ctx.known_short_names:
                    missing.append(ref)
            missing = sorted(set(missing))[:5]
            if missing:
                refs = ", ".join(f"`{m}`" for m in missing)
                out.append(RawGap(
                    type=GapType.DOC_CODE_DRIFT,
                    primary_chunk_id=c.chunk_id,
                    title=f"Docs reference unknown symbol(s): {refs}",
                    detail=f"{c.file} references {refs}, which no longer exist in the code "
                           "(renamed/removed).",
                    suggestion="Update the documentation to match the current code.",
                    confidence=0.5,  # heuristic; backticked tokens may not be symbols
                    impact=0.0,
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


def detectors() -> list:
    return [DocstringDriftDetector(), DocCodeDriftDetector()]
