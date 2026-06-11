"""Chunk model + enums (docs/04 §4.1–4.2). Phase 0 populates the core fields; graph
fields (calls_out/called_by/has_test) default empty until Phase 3."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Language(str, Enum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    TSX = "tsx"
    JSX = "jsx"
    MARKDOWN = "markdown"
    OTHER = "other"


class ChunkType(str, Enum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    TEST = "test"
    DOC = "doc"


class Chunk(BaseModel):
    """The unit of indexing (docs/04 §4.2)."""

    chunk_id: str
    repo_id: str

    type: ChunkType
    name: str
    file: str
    language: Language
    code: str
    docstring: str | None = None
    imports: list[str] = Field(default_factory=list)
    decorators: list[str] = Field(default_factory=list)
    calls_out: list[str] = Field(default_factory=list)
    called_by: list[str] = Field(default_factory=list)
    has_test: bool = False
    last_modified_commit: str | None = None

    symbol_path: str
    signature: str | None = None
    parent_symbol: str | None = None
    start_line: int
    end_line: int
    is_exported: bool = False
    is_entrypoint: bool = False
    base_classes: list[str] = Field(default_factory=list)  # CLASS chunks only (contract_drift)
    external_calls: list[str] = Field(default_factory=list)
    # API endpoints this chunk *serves* (route decorators) vs *calls* (fetch/axios URLs) —
    # used to infer cross-repo frontend↔backend edges without an explicit link (docs/13 §13.4).
    provided_routes: list[str] = Field(default_factory=list)
    consumed_routes: list[str] = Field(default_factory=list)
    # Transient: pre-resolution call expressions collected by chunkers; the Phase 3
    # resolver turns these into calls_out chunk-id edges (docs/04 §4.2, docs/06 §6.4).
    raw_call_sites: list[str] = Field(default_factory=list)
    content_hash: str
    last_modified_ts: int | None = None
    embedding_model: str | None = None
    chunk_version: int = 1
    # ── git enrichment (historical layer) ──
    churn_count: int | None = None   # commits touching this file
    last_author: str | None = None   # email of last committer
