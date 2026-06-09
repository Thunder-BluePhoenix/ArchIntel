"""MemoryModule — the SynapseOS adapter over `core.engine` (docs/22 §22.7).

THIN by design: every method is one delegation to the engine. It imports ONLY core
(`engine` + provider protocols) — never `api/`, `jobs/`, or any web framework — so the
same engine that powers the API/CLI is exposed to a host as structured, in-process memory.
All business logic lives in the engine; a fix there fixes API + CLI + SynapseOS at once.
"""

from __future__ import annotations

from archintel.config import Settings, get_settings
from archintel.core.engine import ArchIntelEngine
from archintel.core.models.gap import Gap
from archintel.core.models.graph import GraphSlice
from archintel.core.models.repo import RepoRecord, RepoStatus
from archintel.core.models.synapse import ConsistencyReport, StructuredRecall
from archintel.core.providers.base import EmbeddingProvider, LLMProvider


class MemoryModule:
    """ArchIntel as a codebase memory provider for SynapseOS (docs/22 §22.2)."""

    def __init__(
        self,
        llm_provider: LLMProvider | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._engine = ArchIntelEngine(
            settings or get_settings(), llm=llm_provider, embedder=embedding_provider
        )

    def index(self, repo_url: str, ref: str | None = None, force: bool = False) -> str:
        return self._engine.index(repo_url, ref=ref, force_reindex=force).repo_id

    def recall(
        self, repo_id: str, query: str, top_k: int = 12, expand_hops: int = 1,
        session_id: str | None = None,
    ) -> StructuredRecall:
        return self._engine.recall(
            repo_id, query, top_k=top_k, expand_hops=expand_hops, session_id=session_id
        )

    def recall_gaps(self, repo_id: str, family: str | None = None) -> list[Gap]:
        return self._engine.recall_gaps(repo_id, family=family)

    def recall_graph(self, repo_id: str, focus: str | None = None, depth: int = 2) -> GraphSlice:
        return self._engine.recall_graph(repo_id, focus=focus, depth=depth)

    def check_before_write(self, repo_id: str, description: str) -> ConsistencyReport:
        return self._engine.check_before_write(repo_id, description)

    def remember(
        self, repo_id: str, session_id: str | None, question: str, answer: str,
        citation_ids: list[str],
    ) -> None:
        self._engine.remember(repo_id, question, answer, citation_ids, session_id=session_id)

    def status(self, repo_id: str) -> RepoStatus:
        return self._engine.status(repo_id)

    def forget(self, repo_id: str) -> None:
        self._engine.forget(repo_id)

    def list_indexed(self) -> list[RepoRecord]:
        return self._engine.list_indexed()
