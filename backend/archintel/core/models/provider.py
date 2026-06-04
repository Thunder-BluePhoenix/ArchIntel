"""Provider data models (docs/04 §4.7)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProviderCapabilities(BaseModel):
    streaming: bool
    tools: bool = False
    vision: bool = False
    context_window: int
    max_output_tokens: int


class Completion(BaseModel):
    text: str
    model: str
    provider: str
    usage: dict[str, int] = Field(default_factory=dict)
    stop_reason: str | None = None


class CompletionChunk(BaseModel):
    delta: str
    done: bool = False
    usage: dict[str, int] | None = None


class EmbeddingResult(BaseModel):
    vectors: list[list[float]]
    model: str
    dimension: int
