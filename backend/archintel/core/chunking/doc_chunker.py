"""Markdown / docs chunker (docs/06 §6.2).

Splits a markdown file into DOC chunks at heading boundaries, so each section (with its
heading as the symbol name) is independently retrievable and can later be checked for
doc↔code drift / staleness (docs/06 §6.5). Never raises on bad input.
"""

from __future__ import annotations

import re

from archintel.core.chunking.base import build_chunk
from archintel.core.models.chunk import Chunk, ChunkType, Language

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
# reST: a title line followed by an underline of one repeated punctuation char.
_RST_UNDERLINE_RE = re.compile(r"^([=\-~^\"'`#*+])\1{2,}\s*$")


class DocChunker:
    """Chunk markdown files into per-heading DOC chunks."""

    def can_handle(self, path: str) -> bool:
        return path.lower().endswith((".md", ".markdown", ".rst"))

    def chunk(self, repo_id: str, path: str, source: str, embedding_model: str) -> list[Chunk]:
        if not source.strip():
            return []
        lines = source.splitlines()
        # Find heading line indices (0-based).
        sections: list[tuple[int, str]] = []  # (line_idx, heading_text)
        rst = path.lower().endswith(".rst")
        for i, line in enumerate(lines):
            if rst:
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                if (line.strip() and not _RST_UNDERLINE_RE.match(line)
                        and _RST_UNDERLINE_RE.match(nxt) and len(nxt.strip()) >= len(line.strip())):
                    sections.append((i, line.strip()))
                continue
            m = _HEADING_RE.match(line)
            if m:
                sections.append((i, m.group(2).strip()))

        if not sections:
            # No headings → one DOC chunk for the whole file.
            return [self._mk(repo_id, path, source, path, path, 1, len(lines), embedding_model)]

        chunks: list[Chunk] = []
        # Preamble before the first heading, if any non-blank content.
        if sections[0][0] > 0 and "".join(lines[: sections[0][0]]).strip():
            chunks.append(
                self._mk(repo_id, path, "\n".join(lines[: sections[0][0]]),
                         f"{path}#preamble", f"{path}#preamble", 1, sections[0][0], embedding_model)
            )
        for idx, (start, heading) in enumerate(sections):
            end = sections[idx + 1][0] if idx + 1 < len(sections) else len(lines)
            code = "\n".join(lines[start:end])
            if not code.strip():
                continue
            anchor = _slug(heading)
            chunks.append(
                self._mk(repo_id, path, code, heading, f"{path}#{anchor}",
                         start + 1, end, embedding_model)
            )
        return chunks

    def _mk(self, repo_id, path, code, name, symbol_path, start, end, embedding_model) -> Chunk:
        chunk = build_chunk(
            repo_id=repo_id, path=path, language=Language.MARKDOWN, code=code,
            name=name, symbol_path=symbol_path, start_line=start, end_line=end,
            chunk_type=ChunkType.DOC, embedding_model=embedding_model,
        )
        # The heading line itself is the section's "docstring" summary.
        first = code.splitlines()[0] if code.splitlines() else ""
        chunk.docstring = first.lstrip("#").strip() or None
        return chunk


def _slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-") or "section"
