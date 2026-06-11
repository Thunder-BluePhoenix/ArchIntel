"""ChunkView — the read model returned by GET /chunks (citation drill-down, docs/05 §5.7).

A trimmed projection of a stored chunk for display: the code plus the metadata a client
needs to render and link it (file, line span, symbol, language).
"""

from __future__ import annotations

from pydantic import BaseModel


class ChunkView(BaseModel):
    chunk_id: str
    repo_id: str
    file: str
    symbol_path: str
    type: str
    language: str
    start_line: int
    end_line: int
    code: str
    churn_count: int | None = None
    last_author: str | None = None
