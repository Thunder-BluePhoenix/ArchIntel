"""Python AST chunker via the stdlib `ast` module (docs/06 §6.2.1).

Emits one chunk per function / method / class, plus a MODULE chunk for the file's
top-level preamble (imports + module-level statements). Extracts docstrings, decorators,
signatures, imports, export/entrypoint flags, and raw call sites (for the Phase 3 call
graph). Never raises on malformed input — returns [] so the pipeline skips-and-continues
(docs/26 §2d).
"""

from __future__ import annotations

import ast

from archintel.core.chunking.base import build_chunk, is_test_path
from archintel.core.models.chunk import Chunk, ChunkType, Language

# Decorator suffixes that mark a route / CLI entrypoint (docs/06 §6.2.1).
_ENTRYPOINT_DECORATORS = (
    "get", "post", "put", "patch", "delete", "route",  # web routes
    "command", "callback", "group",                     # click / typer
)
# Call names that imply external I/O (used later for the no-error-handling gap, docs/06 §6.5).
_IO_CALL_HINTS = ("open", "request", "get", "post", "connect", "execute", "fetch")


class PythonChunker:
    """Chunk Python source into AST-aware function/class/method/module chunks."""

    def __init__(self, oversize_lines: int = 400) -> None:
        self._oversize_lines = oversize_lines

    def can_handle(self, path: str) -> bool:
        return path.endswith(".py")

    def chunk(self, repo_id: str, path: str, source: str, embedding_model: str) -> list[Chunk]:
        if not source.strip():
            return []
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError):
            return []  # malformed → skip-and-continue

        lines = source.splitlines()
        module_name = _module_name(path)
        imports = _collect_imports(tree)
        exported = _dunder_all(tree)
        is_test_file = is_test_path(path)

        chunks: list[Chunk] = []
        preamble_end = 0  # last line consumed by a def/class; rest becomes the MODULE chunk

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                chunks.extend(
                    self._build_callable(
                        repo_id, path, lines, node, module_name, imports, exported,
                        is_test_file, embedding_model, parent=None,
                        chunk_type=ChunkType.TEST if is_test_file or node.name.startswith("test_")
                        else ChunkType.FUNCTION,
                    )
                )
                preamble_end = max(preamble_end, _end_line(node))
            elif isinstance(node, ast.ClassDef):
                chunks.extend(
                    self._build_class(
                        repo_id, path, lines, node, module_name, imports, exported,
                        is_test_file, embedding_model,
                    )
                )
                preamble_end = max(preamble_end, _end_line(node))

        module_chunk = self._build_module(
            repo_id, path, lines, module_name, imports, embedding_model
        )
        if module_chunk is not None:
            chunks.insert(0, module_chunk)
        return chunks

    # ── builders ──
    def _build_callable(
        self, repo_id, path, lines, node, module_name, imports, exported,
        is_test_file, embedding_model, *, parent, chunk_type,
    ) -> list[Chunk]:
        """Build chunk(s) for one callable. Oversize functions split at statement
        boundaries into a primary chunk + `#partN` continuations (docs/06 §6.2). The primary
        keeps the real symbol_path + signature + ALL call sites (so the graph treats the
        function as one node); continuations are distinct, non-exported, retrieval-only nodes.
        """
        name = node.name
        symbol_path = f"{module_name}.{parent}.{name}" if parent else f"{module_name}.{name}"
        parent_symbol = f"{module_name}.{parent}" if parent else module_name
        segments = self._statement_segments(node)
        calls, externals = _collect_calls(node)  # over the WHOLE function

        chunks: list[Chunk] = []
        for i, (seg_start, seg_end) in enumerate(segments):
            is_part = i > 0  # i==0 is the primary chunk
            part_sp = symbol_path if not is_part else f"{symbol_path}#part{i + 1}"
            part_name = name if not is_part else f"{name}#part{i + 1}"
            code = "\n".join(lines[seg_start - 1 : seg_end])
            chunk = build_chunk(
                repo_id=repo_id, path=path, language=Language.PYTHON, code=code,
                name=part_name, symbol_path=part_sp,
                start_line=seg_start, end_line=seg_end,
                chunk_type=chunk_type, embedding_model=embedding_model,
            )
            chunk.imports = imports
            if is_part:
                # continuation: retrieval-only, not a call-graph/gap subject
                chunk.parent_symbol = symbol_path
                chunk.is_exported = False
            else:
                chunk.docstring = ast.get_docstring(node)
                chunk.decorators = [_decorator_str(d) for d in node.decorator_list]
                chunk.signature = _signature(node)
                chunk.parent_symbol = parent_symbol
                chunk.is_exported = _is_exported(name, exported)
                chunk.is_entrypoint = _is_entrypoint(name, chunk.decorators)
                chunk.raw_call_sites = calls
                chunk.external_calls = externals
            chunks.append(chunk)
        return chunks

    def _build_class(
        self, repo_id, path, lines, node, module_name, imports, exported,
        is_test_file, embedding_model,
    ) -> list[Chunk]:
        out: list[Chunk] = []
        symbol_path = f"{module_name}.{node.name}"
        # Class chunk = header + class-level docstring + attribute assignments (not method bodies).
        class_code = self._class_header_segment(lines, node)
        cls = build_chunk(
            repo_id=repo_id, path=path, language=Language.PYTHON, code=class_code,
            name=node.name, symbol_path=symbol_path,
            start_line=node.lineno, end_line=_end_line(node),
            chunk_type=ChunkType.CLASS, embedding_model=embedding_model,
        )
        cls.docstring = ast.get_docstring(node)
        cls.decorators = [_decorator_str(d) for d in node.decorator_list]
        cls.imports = imports
        cls.parent_symbol = module_name
        cls.is_exported = _is_exported(node.name, exported)
        cls.base_classes = [_base_str(b) for b in node.bases]
        cls.signature = f"class {node.name}({', '.join(cls.base_classes)})"
        out.append(cls)

        is_test_class = node.name.startswith("Test")
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_type = (
                    ChunkType.TEST
                    if (is_test_file or is_test_class or item.name.startswith("test_"))
                    else ChunkType.METHOD
                )
                out.extend(
                    self._build_callable(
                        repo_id, path, lines, item, module_name, imports, exported,
                        is_test_file, embedding_model, parent=node.name, chunk_type=method_type,
                    )
                )
        return out

    def _build_module(
        self, repo_id, path, lines, module_name, imports, embedding_model
    ) -> Chunk | None:
        """MODULE chunk = top-level statements that are NOT defs/classes (imports, constants)."""
        tree = ast.parse("\n".join(lines)) if lines else None
        if tree is None:
            return None
        keep_lines: set[int] = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for ln in range(node.lineno, _end_line(node) + 1):
                keep_lines.add(ln)
        if not keep_lines:
            return None
        first, last = min(keep_lines), max(keep_lines)
        code = "\n".join(lines[first - 1 : last])
        if not code.strip():
            return None
        chunk = build_chunk(
            repo_id=repo_id, path=path, language=Language.PYTHON, code=code,
            name=module_name, symbol_path=module_name,
            start_line=first, end_line=last,
            chunk_type=ChunkType.MODULE, embedding_model=embedding_model,
        )
        chunk.imports = imports
        chunk.is_entrypoint = "__main__" in code
        return chunk

    # ── source slicing ──
    def _statement_segments(self, node: ast.AST) -> list[tuple[int, int]]:
        """Line ranges for a callable. One segment if within budget; otherwise split at
        top-level body-statement boundaries so no segment exceeds ~oversize_lines (docs/06 §6.2)."""
        start = _decorator_start(node)
        end = _end_line(node)
        if (end - start) <= self._oversize_lines:
            return [(start, end)]
        body = getattr(node, "body", [])
        if not body:
            return [(start, end)]
        segments: list[tuple[int, int]] = []
        seg_start = start  # first segment carries decorators + signature
        for stmt in body:
            s_end = _end_line(stmt)
            if (s_end - seg_start) >= self._oversize_lines:
                segments.append((seg_start, s_end))
                seg_start = s_end + 1
        if seg_start <= end:
            segments.append((seg_start, end))
        return segments or [(start, end)]

    @staticmethod
    def _class_header_segment(lines: list[str], node: ast.ClassDef) -> str:
        """Class header through its docstring + every non-method body item.

        Methods get their own chunks. Everything else in the body (class-level assignments,
        nested classes) is kept here, including items that come *after* the first method;
        otherwise that code would appear in no chunk at all and be invisible to retrieval
        and to the gap detectors (e.g. an import used only by a nested class).
        """
        end = node.lineno
        trailing: list[str] = []
        seen_method = False
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                seen_method = True
                continue
            if not seen_method:
                end = _end_line(item)
            else:
                trailing.append("\n".join(lines[_decorator_start(item) - 1 : _end_line(item)]))
        start = _decorator_start(node)
        return "\n".join([*lines[start - 1 : end], *trailing])


# ── module-level helpers ──
def _module_name(path: str) -> str:
    return path.removesuffix(".py").replace("/", ".").replace("\\", ".")


def _end_line(node: ast.AST) -> int:
    end = getattr(node, "end_lineno", None)
    if end is not None:
        return int(end)
    return int(getattr(node, "lineno", 1))


def _decorator_start(node: ast.AST) -> int:
    decorators = getattr(node, "decorator_list", [])
    if decorators:
        return min(d.lineno for d in decorators)
    return getattr(node, "lineno", 1)


def _decorator_str(node: ast.expr) -> str:
    try:
        return "@" + ast.unparse(node)
    except Exception:  # noqa: BLE001
        return "@<decorator>"


def _base_str(node: ast.expr) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001
        return "?"


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        args = ast.unparse(node.args)
    except Exception:  # noqa: BLE001
        args = "..."
    ret = ""
    if node.returns is not None:
        try:
            ret = f" -> {ast.unparse(node.returns)}"
        except Exception:  # noqa: BLE001
            ret = ""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({args}){ret}"


def _collect_imports(tree: ast.Module) -> list[str]:
    imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.append("import " + ", ".join(a.name for a in node.names))
        elif isinstance(node, ast.ImportFrom):
            mod = ("." * (node.level or 0)) + (node.module or "")
            names = ", ".join(a.name for a in node.names)
            imports.append(f"from {mod} import {names}")
    return imports


def _dunder_all(tree: ast.Module) -> set[str] | None:
    """Return the set of names in __all__ if present, else None (no explicit export list)."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    try:
                        value = ast.literal_eval(node.value)
                        return {str(v) for v in value}
                    except Exception:  # noqa: BLE001
                        return None
    return None


def _is_exported(name: str, exported: set[str] | None) -> bool:
    if exported is not None:
        return name in exported
    return not name.startswith("_")


def _is_entrypoint(name: str, decorators: list[str]) -> bool:
    if name == "main":
        return True
    for dec in decorators:
        tail = dec.lstrip("@").split("(")[0].split(".")[-1].lower()
        if tail in _ENTRYPOINT_DECORATORS:
            return True
    return False


def _collect_calls(node: ast.AST) -> tuple[list[str], list[str]]:
    """Return (intra-repo-candidate call names, external/io call names) from a function body.

    Phase 1 records the *call expression names*; the Phase 3 resolver turns these into
    chunk-id edges. External/I/O-looking calls are also flagged for later gap detection.
    """
    calls: list[str] = []
    externals: list[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            target = _call_name(sub.func)
            if not target:
                continue
            calls.append(target)
            tail = target.split(".")[-1].lower()
            if any(hint in tail for hint in _IO_CALL_HINTS):
                externals.append(target)
    # de-dupe, preserve order
    return _dedupe(calls), _dedupe(externals)


def _call_name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        try:
            return ast.unparse(func)
        except Exception:  # noqa: BLE001
            return func.attr
    return None


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out
