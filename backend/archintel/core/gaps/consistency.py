"""Consistency detectors (docs/06 §6.5): two sources disagree.

docstring_drift (docstring ↔ signature) · doc_code_drift (docs ↔ code symbols) ·
test_code_drift (a test imports a now-absent repo symbol) ·
contract_drift (a subclass method's signature diverges from the base it overrides).
"""

from __future__ import annotations

import re
from collections import defaultdict

from archintel.core.gaps.base import GapContext, RawGap
from archintel.core.graph.symbols import short_name
from archintel.core.models.chunk import ChunkType
from archintel.core.models.gap import GapFamily, GapType

_IMPORT_FROM_RE = re.compile(r"^\s*from\s+(\S+)\s+import\s+(.+)$")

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


class ContractDriftDetector:
    name = "consistency.contract_drift"
    family = GapFamily.CONSISTENCY
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """A method overriding a base-class method with a divergent param set (docs/06 §6.5)."""
        classes_by_short: dict[str, list] = defaultdict(list)
        methods_by_parent: dict[str, dict] = defaultdict(dict)
        for c in ctx.chunks:
            if c.type is ChunkType.CLASS:
                classes_by_short[short_name(c.symbol_path)].append(c)
            elif c.type is ChunkType.METHOD and c.parent_symbol:
                methods_by_parent[c.parent_symbol][short_name(c.symbol_path)] = c

        out: list[RawGap] = []
        for sub in ctx.chunks:
            if sub.type is not ChunkType.CLASS or not sub.base_classes:
                continue
            sub_methods = methods_by_parent.get(sub.symbol_path, {})
            for base_ref in sub.base_classes:
                candidates = classes_by_short.get(short_name(base_ref), [])
                if len(candidates) != 1:
                    continue  # external/ambiguous base → can't compare
                base = candidates[0]
                base_methods = methods_by_parent.get(base.symbol_path, {})
                for mname, sub_m in sub_methods.items():
                    base_m = base_methods.get(mname)
                    if base_m is None or not sub_m.signature or not base_m.signature:
                        continue
                    if _signature_params(sub_m.signature) != _signature_params(base_m.signature):
                        out.append(RawGap(
                            type=GapType.CONTRACT_DRIFT,
                            primary_chunk_id=sub_m.chunk_id,
                            title=f"`{sub.name}.{mname}` diverges from base `{base.name}.{mname}`",
                            detail=(f"Override signature {sub_m.signature} differs from the base "
                                    f"{base_m.signature} — the interface contract drifted."),
                            suggestion="Align the override's parameters with the base method.",
                            confidence=0.6,
                            impact=ctx.impact(sub_m),
                            evidence=[ctx.evidence_for(sub_m, related_chunk_id=base_m.chunk_id)],
                        ))
        return out


class TestCodeDriftDetector:
    name = "consistency.test_code_drift"
    family = GapFamily.CONSISTENCY
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """A TEST chunk imports a name from a repo module that no longer exists (docs/06 §6.5)."""
        repo_modules = {c.symbol_path for c in ctx.chunks if c.type is ChunkType.MODULE}

        def is_repo_module(mod: str) -> bool:
            mod = mod.lstrip(".")
            return any(rm == mod or rm.endswith("." + mod) for rm in repo_modules)

        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type is not ChunkType.TEST:
                continue
            missing: list[str] = []
            for imp in c.imports:
                m = _IMPORT_FROM_RE.match(imp)
                if not m or not is_repo_module(m.group(1)):
                    continue
                for raw in m.group(2).split(","):
                    nm = raw.strip().split(" as ")[0].strip().strip("()")
                    if nm and nm != "*" and nm not in ctx.known_short_names:
                        missing.append(nm)
            missing = sorted(set(missing))
            if missing:
                names = ", ".join(f"`{n}`" for n in missing)
                out.append(RawGap(
                    type=GapType.TEST_CODE_DRIFT,
                    primary_chunk_id=c.chunk_id,
                    title=f"Test `{c.name}` imports missing symbol(s): {names}",
                    detail=f"{c.file} imports {names} from a repo module, but they no longer "
                           "exist (renamed/removed) — the test references stale code.",
                    suggestion="Update the test's imports to match the current code.",
                    confidence=0.5,
                    impact=0.0,
                    evidence=[ctx.evidence_for(c)],
                ))
        return out


_ROUTE_PATH_RE = re.compile(r'["\']/?(/[a-zA-Z0-9_/{}.-]+)["\']')
_SNAKE_SEGMENT_RE = re.compile(r'^[a-z][a-z0-9]*(_[a-z0-9]+)+$')
_CAMEL_SEGMENT_RE = re.compile(r'^[a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*$')
_HTTP_DECO_RE = re.compile(r'@\w+\.(get|post|put|delete|patch)\s*\(', re.IGNORECASE)
_ROUTER_FILENAME_RE = re.compile(r'(router|routes|api|app)', re.IGNORECASE)


class InconsistentApiNamingDetector:
    """Route files that mix snake_case and camelCase path segments."""

    name = "consistency.inconsistent_api_naming"
    family = GapFamily.CONSISTENCY
    version = 1

    def detect(self, ctx: GapContext) -> list[RawGap]:
        by_file: dict[str, list] = {}
        for c in ctx.chunks:
            if _HTTP_DECO_RE.search(c.code) or _ROUTER_FILENAME_RE.search(c.file):
                by_file.setdefault(c.file, []).append(c)

        out: list[RawGap] = []
        for file_path, chunks in by_file.items():
            all_code = " ".join(c.code for c in chunks)
            paths = _ROUTE_PATH_RE.findall(all_code)
            snakes, camels = 0, 0
            for path in paths:
                for seg in path.strip("/").split("/"):
                    seg = seg.strip("{}")
                    if _SNAKE_SEGMENT_RE.match(seg):
                        snakes += 1
                    elif _CAMEL_SEGMENT_RE.match(seg):
                        camels += 1
            if snakes >= 1 and camels >= 1:
                anchor = max(chunks, key=lambda c: ctx.impact(c))
                out.append(RawGap(
                    type=GapType.INCONSISTENT_API_NAMING,
                    primary_chunk_id=anchor.chunk_id,
                    title=f"`{file_path}` mixes snake_case and camelCase route paths",
                    detail=(
                        f"Found {snakes} snake_case segment(s) and {camels} camelCase "
                        f"segment(s) in route paths within `{file_path}`. "
                        "Inconsistent naming forces clients to guess the convention."
                    ),
                    suggestion=(
                        f"Pick one convention for `{file_path}` — prefer snake_case for "
                        "REST APIs — and rename the inconsistent routes. "
                        "Update clients and any OpenAPI docs accordingly."
                    ),
                    confidence=0.65,
                    impact=ctx.impact(anchor),
                    churn_factor=ctx.churn_factor(anchor),
                    evidence=[ctx.evidence_for(anchor)],
                ))
        return out


def detectors() -> list:
    return [
        DocstringDriftDetector(),
        DocCodeDriftDetector(),
        ContractDriftDetector(),
        TestCodeDriftDetector(),
        InconsistentApiNamingDetector(),
    ]
