"""Tree-sitter chunker for JS / TS / JSX / TSX (docs/06 §6.2.2).

Walks the parse tree's top-level statements (and class bodies) to emit function / class /
method chunks plus a MODULE chunk, extracting JSDoc/leading-comment docstrings,
signatures, imports, export flags, and raw call sites. Never raises on bad input —
returns [] so the pipeline skips-and-continues.
"""

from __future__ import annotations

from archintel.core.chunking.base import build_chunk, is_test_path
from archintel.core.models.chunk import Chunk, ChunkType, Language

_LANG_BY_EXT = {
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JSX,
    ".mjs": Language.JAVASCRIPT,
    ".cjs": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TSX,
}

_FUNC_NODES = {"function_declaration", "generator_function_declaration"}
_CLASS_NODES = {"class_declaration", "abstract_class_declaration"}
_DECL_WITH_VALUE = {"lexical_declaration", "variable_declaration"}
_TS_TYPE_NODES = {"interface_declaration", "type_alias_declaration", "enum_declaration"}
_CALL_NODES = {"call_expression", "new_expression"}


def _load_parsers():
    """Build tree-sitter parsers per language. Returns {} if tree-sitter is unavailable."""
    try:
        import tree_sitter as ts
        import tree_sitter_javascript as tsjs
        import tree_sitter_typescript as tsts
    except ImportError:
        return {}
    js = ts.Language(tsjs.language())
    tsl = ts.Language(tsts.language_typescript())
    tsx = ts.Language(tsts.language_tsx())
    return {
        Language.JAVASCRIPT: ts.Parser(js),
        Language.JSX: ts.Parser(js),
        Language.TYPESCRIPT: ts.Parser(tsl),
        Language.TSX: ts.Parser(tsx),
    }


class TreeSitterChunker:
    """Chunk JS/TS family source files via tree-sitter."""

    def __init__(self, oversize_lines: int = 400) -> None:
        self._oversize_lines = oversize_lines
        self._parsers = _load_parsers()

    @property
    def available(self) -> bool:
        return bool(self._parsers)

    def can_handle(self, path: str) -> bool:
        return self.available and any(path.endswith(ext) for ext in _LANG_BY_EXT)

    def _language(self, path: str) -> Language:
        for ext, lang in _LANG_BY_EXT.items():
            if path.endswith(ext):
                return lang
        return Language.JAVASCRIPT

    def chunk(self, repo_id: str, path: str, source: str, embedding_model: str) -> list[Chunk]:
        if not source.strip() or not self.available:
            return []
        language = self._language(path)
        parser = self._parsers[language]
        try:
            tree = parser.parse(source.encode("utf-8"))
        except Exception:  # noqa: BLE001 - malformed → skip
            return []

        src = source.encode("utf-8")
        lines = source.splitlines()
        module_name = _module_name(path)
        is_test_file = is_test_path(path)
        imports = _collect_imports(tree.root_node, src)

        chunks: list[Chunk] = []
        consumed: set[int] = set()  # line numbers consumed by a decl (for the MODULE chunk)

        for node in tree.root_node.named_children:
            target, exported = _unwrap_export(node)
            built = self._dispatch(
                repo_id, path, src, lines, target, module_name, imports,
                exported, is_test_file, embedding_model,
            )
            if built:
                chunks.extend(built)
                for ln in range(node.start_point[0], node.end_point[0] + 1):
                    consumed.add(ln)

        module_chunk = self._build_module(
            repo_id, path, lines, consumed, module_name, imports, embedding_model
        )
        if module_chunk is not None:
            chunks.insert(0, module_chunk)
        return chunks

    def _dispatch(
        self, repo_id, path, src, lines, node, module_name, imports,
        exported, is_test_file, embedding_model,
    ) -> list[Chunk]:
        if node.type in _FUNC_NODES:
            return [self._function(repo_id, path, src, lines, node, module_name, imports,
                                   exported, is_test_file, embedding_model, parent=None)]
        if node.type in _CLASS_NODES:
            return self._class(repo_id, path, src, lines, node, module_name, imports,
                               exported, is_test_file, embedding_model)
        if node.type in _DECL_WITH_VALUE:
            fn = self._arrow_or_fn_binding(
                repo_id, path, src, lines, node, module_name, imports,
                exported, is_test_file, embedding_model,
            )
            return [fn] if fn else []
        if node.type in _TS_TYPE_NODES:
            return [self._type_decl(repo_id, path, src, lines, node, module_name,
                                    imports, exported, embedding_model)]
        return []

    # ── builders ──
    def _function(self, repo_id, path, src, lines, node, module_name, imports,
                  exported, is_test_file, embedding_model, *, parent) -> Chunk:
        name = _field_text(node, "name", src) or "anonymous"
        symbol_path = f"{module_name}.{parent}.{name}" if parent else f"{module_name}.{name}"
        ctype = ChunkType.METHOD if parent else (
            ChunkType.TEST if is_test_file else ChunkType.FUNCTION
        )
        chunk = self._mk(repo_id, path, src, lines, node, name, symbol_path, ctype,
                         self._language(path), embedding_model)
        chunk.signature = _signature(node, src)
        chunk.imports = imports
        chunk.parent_symbol = f"{module_name}.{parent}" if parent else module_name
        chunk.is_exported = exported
        chunk.docstring = _leading_comment(node, lines)
        chunk.decorators = _decorators(node, src)
        chunk.is_entrypoint = name == "main"
        chunk.raw_call_sites, chunk.external_calls = _collect_calls(node, src)
        return chunk

    def _arrow_or_fn_binding(self, repo_id, path, src, lines, node, module_name, imports,
                             exported, is_test_file, embedding_model) -> Chunk | None:
        """`const x = () => …` / `const x = function(){}` → a FUNCTION chunk named `x`."""
        declarator = _first_child_of_type(node, "variable_declarator")
        if declarator is None:
            return None
        value = _field(declarator, "value")
        if value is None or value.type not in ("arrow_function", "function_expression",
                                               "function"):
            return None
        name = _field_text(declarator, "name", src) or "anonymous"
        symbol_path = f"{module_name}.{name}"
        ctype = ChunkType.TEST if is_test_file else ChunkType.FUNCTION
        chunk = self._mk(repo_id, path, src, lines, node, name, symbol_path, ctype,
                         self._language(path), embedding_model)
        chunk.signature = f"{name} = {_signature(value, src)}"
        chunk.imports = imports
        chunk.parent_symbol = module_name
        chunk.is_exported = exported
        chunk.docstring = _leading_comment(node, lines)
        chunk.is_entrypoint = name == "main"
        chunk.raw_call_sites, chunk.external_calls = _collect_calls(value, src)
        return chunk

    def _class(self, repo_id, path, src, lines, node, module_name, imports,
               exported, is_test_file, embedding_model) -> list[Chunk]:
        name = _field_text(node, "name", src) or "AnonymousClass"
        symbol_path = f"{module_name}.{name}"
        cls = self._mk(repo_id, path, src, lines, node, name, symbol_path,
                       ChunkType.CLASS, self._language(path), embedding_model,
                       header_only=True)
        cls.imports = imports
        cls.parent_symbol = module_name
        cls.is_exported = exported
        cls.docstring = _leading_comment(node, lines)
        cls.decorators = _decorators(node, src)
        cls.signature = f"class {name}"
        out = [cls]

        body = _field(node, "body")
        if body is not None:
            for member in body.named_children:
                if member.type in ("method_definition", "method_signature"):
                    mname = _field_text(member, "name", src) or "method"
                    msym = f"{symbol_path}.{mname}"
                    mtype = ChunkType.METHOD
                    m = self._mk(repo_id, path, src, lines, member, mname, msym, mtype,
                                 self._language(path), embedding_model)
                    m.signature = _signature(member, src)
                    m.imports = imports
                    m.parent_symbol = symbol_path
                    m.docstring = _leading_comment(member, lines)
                    m.decorators = _decorators(member, src)
                    m.raw_call_sites, m.external_calls = _collect_calls(member, src)
                    out.append(m)
        return out

    def _type_decl(self, repo_id, path, src, lines, node, module_name, imports,
                   exported, embedding_model) -> Chunk:
        name = _field_text(node, "name", src) or "Type"
        chunk = self._mk(repo_id, path, src, lines, node, name, f"{module_name}.{name}",
                         ChunkType.CLASS, self._language(path), embedding_model)
        chunk.imports = imports
        chunk.parent_symbol = module_name
        chunk.is_exported = exported
        chunk.docstring = _leading_comment(node, lines)
        chunk.signature = f"{node.type.split('_')[0]} {name}"
        return chunk

    def _build_module(self, repo_id, path, lines, consumed, module_name, imports,
                      embedding_model) -> Chunk | None:
        keep = [i for i in range(len(lines)) if i not in consumed and lines[i].strip()]
        if not keep:
            return None
        first, last = min(keep), max(keep)
        code = "\n".join(lines[first : last + 1])
        if not code.strip():
            return None
        chunk = build_chunk(
            repo_id=repo_id, path=path, language=self._language(path), code=code,
            name=module_name, symbol_path=module_name,
            start_line=first + 1, end_line=last + 1,
            chunk_type=ChunkType.MODULE, embedding_model=embedding_model,
        )
        chunk.imports = imports
        return chunk

    def _mk(self, repo_id, path, src, lines, node, name, symbol_path, ctype, language,
            embedding_model, *, header_only=False) -> Chunk:
        start = node.start_point[0]
        end = node.end_point[0]
        if header_only:
            body = _field(node, "body")
            header_end = (body.start_point[0] if body is not None else end)
            code = "\n".join(lines[start : header_end + 1])
        else:
            span = end - start
            if span > self._oversize_lines:  # oversize fallback (docs/06 §6.2)
                head = lines[start : start + self._oversize_lines // 2]
                tail = lines[end - self._oversize_lines // 2 : end + 1]
                code = "\n".join([*head, "  // … [truncated] …", *tail])
            else:
                code = "\n".join(lines[start : end + 1])
        return build_chunk(
            repo_id=repo_id, path=path, language=language, code=code,
            name=name, symbol_path=symbol_path,
            start_line=start + 1, end_line=end + 1,
            chunk_type=ctype, embedding_model=embedding_model,
        )


# ── tree helpers ──
def _text(node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", "replace")


def _field(node, name: str):
    return node.child_by_field_name(name)


def _field_text(node, name: str, src: bytes) -> str | None:
    child = node.child_by_field_name(name)
    return _text(child, src) if child is not None else None


def _first_child_of_type(node, type_name: str):
    for child in node.named_children:
        if child.type == type_name:
            return child
    return None


def _unwrap_export(node):
    """Return (inner_decl, is_exported) — unwraps `export …` / `export default …`."""
    if node.type == "export_statement":
        for child in node.named_children:
            if child.type not in ("decorator",):
                return child, True
        return node, True
    return node, False


def _signature(node, src: bytes) -> str:
    params = _field(node, "parameters")
    params_txt = _text(params, src) if params is not None else "()"
    ret = _field(node, "return_type")
    ret_txt = (" " + _text(ret, src)) if ret is not None else ""
    name = _field_text(node, "name", src) or ""
    return f"{name}{params_txt}{ret_txt}".strip()


def _decorators(node, src: bytes) -> list[str]:
    out: list[str] = []
    for child in node.children:
        if child.type == "decorator":
            out.append(_text(child, src))
    return out


def _leading_comment(node, lines: list[str]) -> str | None:
    """Return a JSDoc/line comment immediately preceding the node, if any."""
    start = node.start_point[0]
    idx = start - 1
    collected: list[str] = []
    while idx >= 0:
        stripped = lines[idx].strip()
        if not stripped:
            break
        if stripped.startswith(("*", "/**", "//", "*/")) or stripped.endswith("*/"):
            collected.insert(0, lines[idx])
            idx -= 1
            continue
        break
    text = "\n".join(collected).strip()
    return text or None


def _collect_imports(root, src: bytes) -> list[str]:
    out: list[str] = []
    for child in root.named_children:
        if child.type in ("import_statement", "import_alias"):
            out.append(_text(child, src).strip())
    return out


def _collect_calls(node, src: bytes) -> tuple[list[str], list[str]]:
    calls: list[str] = []
    externals: list[str] = []
    io_hints = ("fetch", "axios", "request", "get", "post", "query", "exec", "open")

    def walk(n) -> None:
        if n.type in _CALL_NODES:
            fn = _field(n, "function") or _field(n, "constructor")
            if fn is not None:
                name = _text(fn, src)
                calls.append(name)
                tail = name.split(".")[-1].lower()
                if any(h in tail for h in io_hints):
                    externals.append(name)
        for c in n.named_children:
            walk(c)

    walk(node)
    return _dedupe(calls), _dedupe(externals)


def _module_name(path: str) -> str:
    base = path
    for ext in _LANG_BY_EXT:
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return base.replace("/", ".").replace("\\", ".")


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out
