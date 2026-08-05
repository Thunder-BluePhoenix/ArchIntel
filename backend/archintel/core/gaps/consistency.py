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

_REST_PARAM_RE = re.compile(r":param\s+(?:[^:]*\s)?\*{0,2}(\w+)\s*:")   # :param [type] name:
_JSDOC_PARAM_RE = re.compile(r"@param\s+(?:\{[^}]*\}\s+)?\[?(\w+)")
_SECTION_RE = re.compile(r"^\s*(Args|Arguments|Parameters|Params|Keyword Args|Keyword Arguments)"
                         r"\s*:?\s*$")
_NUMPY_RULE_RE = re.compile(r"^\s*-{3,}\s*$")
_GOOGLE_ENTRY_RE = re.compile(r"^(\s+)\*{0,2}(\w+)\s*(?:\([^)]*\))?\s*:")
_NUMPY_ENTRY_RE = re.compile(r"^(\s*)\*{0,2}(\w+)\s*:(?:\s|$)")
# Backticked code-like tokens in docs (snake_case, CamelCase, or dotted paths).
_DOC_REF_RE = re.compile(r"`([A-Za-z_][\w.]*[\w])`")
_CODELIKE_RE = re.compile(r"(_|[a-z][A-Z]|\.)")


def _documented_params(doc: str) -> set[str]:
    """Param names a docstring documents: reST/JSDoc anywhere; Google/NumPy entries only
    inside an Args/Parameters section (so prose lines ending in ':' aren't misread)."""
    found = set(_REST_PARAM_RE.findall(doc)) | set(_JSDOC_PARAM_RE.findall(doc))
    lines = doc.splitlines()
    i = 0
    while i < len(lines):
        if not _SECTION_RE.match(lines[i]):
            i += 1
            continue
        header_indent = len(lines[i]) - len(lines[i].lstrip())
        numpy = i + 1 < len(lines) and bool(_NUMPY_RULE_RE.match(lines[i + 1]))
        j = i + (2 if numpy else 1)
        entry_indent: int | None = None
        while j < len(lines):
            ln = lines[j]
            if not ln.strip():
                if not numpy:
                    break
                j += 1
                continue
            indent = len(ln) - len(ln.lstrip())
            if indent < header_indent or (indent == header_indent and not numpy):
                break  # dedent → section over
            if numpy and j + 1 < len(lines) and _NUMPY_RULE_RE.match(lines[j + 1]):
                break  # next NumPy section header
            m = (_NUMPY_ENTRY_RE if numpy else _GOOGLE_ENTRY_RE).match(ln)
            if m and (entry_indent is None or len(m.group(1)) == entry_indent):
                entry_indent = len(m.group(1))
                found.add(m.group(2))
            j += 1
        i = j
    return found


def _split_params(signature: str | None) -> list[str]:
    """Top-level comma split of a signature's parameter list (bracket/quote aware)."""
    if not signature or "(" not in signature:
        return []
    start = signature.index("(") + 1
    depth, quote, buf, parts = 0, "", [], []
    for ch in signature[start:]:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        parts.append("".join(buf).strip())
    return parts


def _params(signature: str | None) -> list[tuple[str, str, bool]]:
    """[(name, kind, has_default)]; kind: 'pos' | 'var' (*args) | 'kw' (**kwargs)."""
    out: list[tuple[str, str, bool]] = []
    for token in _split_params(signature):
        if token in ("self", "cls", "*", "/") or not token:
            continue
        kind = "kw" if token.startswith("**") else "var" if token.startswith("*") else "pos"
        name = re.split(r"[:=\s]", token.lstrip("*"), maxsplit=1)[0].strip()
        if name and name.isidentifier() and name not in ("self", "cls"):
            out.append((name, kind, "=" in token))
    return out


def _signature_params(signature: str | None) -> set[str]:
    """Parameter names of a rendered signature (self/cls excluded)."""
    return {n for n, _, _ in _params(signature)}


class DocstringDriftDetector:
    name = "consistency.docstring_drift"
    family = GapFamily.CONSISTENCY
    version = 2

    def detect(self, ctx: GapContext) -> list[RawGap]:
        out: list[RawGap] = []
        for c in ctx.chunks:
            if c.type not in (ChunkType.FUNCTION, ChunkType.METHOD) or not c.docstring:
                continue
            documented = _documented_params(c.docstring) - {"self", "cls"}
            if not documented:
                continue
            params = _params(c.signature)
            if any(k == "kw" for _, k, _ in params):
                continue  # **kwargs: documented extras are forwarded options, not drift
            actual = {n for n, _, _ in params}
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


def _breaks_substitution(base_sig: str, sub_sig: str) -> bool:
    """True if a caller written against the base signature could break on the override:
    the override drops a base parameter (with no *args/**kwargs to absorb it) or adds a new
    *required* parameter. Extra optional params / added **kwargs are compatible."""
    base, sub = _params(base_sig), _params(sub_sig)
    sub_names = {n for n, _, _ in sub}
    sub_var = any(k == "var" for _, k, _ in sub)
    sub_kw = any(k == "kw" for _, k, _ in sub)
    base_names = {n for n, _, _ in base}
    for n, k, _ in base:
        if k == "pos" and n not in sub_names and not (sub_kw or sub_var):
            return True
    return any(k == "pos" and not d and n not in base_names for n, k, d in sub)


class ContractDriftDetector:
    name = "consistency.contract_drift"
    family = GapFamily.CONSISTENCY
    version = 2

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
                    if mname.startswith("__") and mname.endswith("__") and mname != "__call__":
                        continue  # constructors etc. legitimately differ
                    if _breaks_substitution(base_m.signature, sub_m.signature):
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
    version = 2

    def detect(self, ctx: GapContext) -> list[RawGap]:
        """A TEST chunk imports a name from a repo module that no longer exists (docs/06 §6.5)."""
        repo_modules = {c.symbol_path for c in ctx.chunks if c.type is ChunkType.MODULE}

        def is_repo_module(mod: str) -> bool:
            mod = mod.lstrip(".")
            return any(rm == mod or rm.endswith("." + mod) for rm in repo_modules)

        known = ctx.module_level_names
        out: list[RawGap] = []
        reported_files: set[str] = set()
        for c in ctx.chunks:
            if c.type is not ChunkType.TEST or c.file in reported_files:
                continue
            missing: list[str] = []
            for imp in c.imports:
                m = _IMPORT_FROM_RE.match(imp)
                if not m or not is_repo_module(m.group(1)):
                    continue
                for raw in m.group(2).split(","):
                    nm = raw.strip().split(" as ")[0].strip().strip("()")
                    if nm and nm != "*" and nm not in known:
                        missing.append(nm)
            missing = sorted(set(missing))
            if missing:
                reported_files.add(c.file)  # imports are file-level: report once per file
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
