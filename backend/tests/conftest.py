"""Shared test fixtures.

Provides an engine wired to temp storage paths, the Phase 0 local hash embedder, and a
deterministic fake LLM so the full chat path is testable without an API key or network.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest

from archintel.config import Settings
from archintel.core.engine import ArchIntelEngine
from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)


class FakeLLM:
    """Deterministic LLM provider for tests — echoes that it saw the context."""

    name = "fake"
    _model = "fake-1"

    def __init__(self) -> None:
        self.last_prompt: str | None = None

    def complete(  # noqa: PLR0913
        self, messages: Sequence[dict[str, str]], *, model=None,
        temperature=0.2, max_tokens=1024, system=None,
    ) -> Completion:
        self.last_prompt = messages[-1]["content"]
        # Echo the first cited chunk id if present, to prove grounding.
        text = "Answer based on retrieved context."
        if "[chunk:" in self.last_prompt:
            cid = self.last_prompt.split("[chunk:", 1)[1].split("]", 1)[0]
            text += f" See [chunk:{cid}]."
        return Completion(text=text, model=self._model, provider=self.name,
                          usage={"prompt_tokens": 10, "completion_tokens": 5})

    async def stream(  # noqa: PLR0913
        self, messages: Sequence[dict[str, str]], *, model=None,
        temperature=0.2, max_tokens=1024, system=None,
    ) -> AsyncIterator[CompletionChunk]:
        completion = self.complete(messages, system=system)
        for word in completion.text.split(" "):
            yield CompletionChunk(delta=word + " ", done=False)
        yield CompletionChunk(delta="", done=True, usage=completion.usage)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, tools=False, context_window=8000,
                                    max_output_tokens=1024)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings pointing all local state at a temp dir."""
    return Settings(
        anthropic_api_key="test",
        chroma_persist_dir=str(tmp_path / "chroma"),
        sqlite_path=str(tmp_path / "archintel.db"),
        repo_cache_dir=str(tmp_path / "repos"),
        chunk_window_lines=20,
        embedding_dim=128,
    )


@pytest.fixture
def engine(settings: Settings) -> ArchIntelEngine:
    """An engine using the local embedder + fake LLM (no network / API key needed)."""
    return ArchIntelEngine(settings, llm=FakeLLM())


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    """Create a tiny local 'repo' directory (no git needed; cloner handles local paths)."""
    root = tmp_path / "sample-repo"
    (root / "app").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "app" / "auth.py").write_text(
        "def verify_token(token):\n"
        "    '''Verify an auth token and return the user.'''\n"
        "    return lookup_user(token)\n\n\n"
        "def lookup_user(token):\n"
        "    return {'id': 1, 'token': token}\n",
        encoding="utf-8",
    )
    (root / "app" / "routing.py").write_text(
        "def dispatch_request(request):\n"
        "    '''Route a request to its handler.'''\n"
        "    handler = match_route(request.path)\n"
        "    return handler(request)\n\n\n"
        "def match_route(path):\n"
        "    return lambda r: 'ok'\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_auth.py").write_text(
        "from app.auth import verify_token\n\n"
        "def test_verify_token():\n"
        "    assert verify_token('x')['id'] == 1\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# Sample\n\nA tiny repo for ArchIntel Phase 0 tests. Routing is handled in routing.py.\n",
        encoding="utf-8",
    )
    return root
